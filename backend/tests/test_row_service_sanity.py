"""Small sanity checks for services/row_service.py (dedicated tests come later)."""
import json

import pytest
from fastapi import HTTPException
from sqlalchemy import func, select

from app.models.audit import AuditRecord
from app.models.customer import Customer, CustomerAlias
from app.models.entry import Entry
from app.models.page import Page
from app.models.page_row import PageRow
from app.services import page_service as ps
from app.services import row_service as rs
from app.services.corrections_logger import CorrectionsLogger
from app.services.image_store import LocalImageStore
from app.services.reader_gateway import ReaderGateway
from tests.helpers import (
    FakeReaderFactory,
    RecordingSleeper,
    make_settings,
    png_bytes,
    raw_page,
    raw_row,
)

PRIMARY = "primary-test-model"


def _code(exc: HTTPException) -> str:
    return exc.detail.get("error_code") or exc.detail["code"]


@pytest.fixture
def env(db, tmp_path):
    settings = make_settings(tmp_path, fallback_model=None)
    store = LocalImageStore(settings.page_image_dir)
    corrections = CorrectionsLogger(settings.corrections_dir)
    gateway = ReaderGateway(
        FakeReaderFactory(
            {PRIMARY: [raw_page([raw_row(customer="Ali"), raw_row(customer="Sara", amount_text=None)])]}
        ),
        RecordingSleeper(),
        settings,
    )
    ali = Customer(name="Ali")
    db.add(ali)
    db.commit()
    prepared = ps.inspect_upload(png_bytes(seed=1))
    page = ps.store_new_page(db, store, prepared, year=2024, page_number=1)
    db.commit()
    claimed = ps.begin_read(db, page.id)
    page = ps.persist_success(db, claimed, ps.run_read(db, store, gateway, claimed))
    rows = db.scalars(select(PageRow).order_by(PageRow.line_number)).all()
    return {
        "db": db, "page": page, "store": store, "log": corrections, "dir": settings.corrections_dir,
        "r1": rows[0].id, "r2": rows[1].id, "ali": ali.id,
    }


def _actions(db, action):
    return [a for a in db.scalars(select(AuditRecord)).all() if a.action_type == action]


def test_edit_changes_audits_and_logs_corrections(env):
    db = env["db"]
    out = rs.edit_row(db, env["page"], env["r2"], {"amount_paisa": 5000, "type": "jama"}, env["log"], env["store"])
    assert out.fields.amount_paisa.current == 5000 and out.fields.amount_paisa.ai is None
    assert out.fields.amount_paisa.confidence == "high" and out.fields.amount_paisa.edited
    assert not out.fields.amount_paisa.unclear and out.notices == []
    assert len(_actions(db, "page_row.update")) == 2
    files = sorted(p.suffix for p in env["dir"].iterdir())
    assert files == [".json", ".json", ".png", ".png"]
    records = [json.loads(p.read_text(encoding="utf-8")) for p in env["dir"].glob("*.json")]
    amount = next(r for r in records if r["field"] == "amount_paisa")
    assert amount["ai_value"] is None and amount["corrected_value"] == 5000
    assert amount["previous_value"] is None and amount["page"]["page_id"] == env["page"].id
    assert db.scalar(select(func.count()).select_from(Entry)) == 0


def test_same_value_patch_is_a_noop_and_errors_change_nothing(env):
    db = env["db"]
    row = db.get(PageRow, env["r1"])
    same = {"amount_paisa": row.amount_paisa_current, "item": row.item_current}
    out = rs.edit_row(db, env["page"], env["r1"], same, env["log"], env["store"])
    assert out.notices == [] and not out.fields.amount_paisa.edited
    assert _actions(db, "page_row.update") == [] and not env["dir"].exists()
    for patch, code in (({"amount_paisa": 1.5}, "FLOAT_MONEY_VALUE"), ({}, "NO_FIELDS_TO_UPDATE"),
                        ({"type": "x"}, "INVALID_ENTRY_TYPE"), ({"date": None}, "VALIDATION_ERROR")):
        with pytest.raises(HTTPException) as exc:
            rs.edit_row(db, env["page"], env["r1"], patch, env["log"], env["store"])
        assert _code(exc.value) == code
    with pytest.raises(HTTPException) as exc:
        rs.edit_row(db, env["page"], "nope", {"item": "x"}, env["log"], env["store"])
    assert _code(exc.value) == "ROW_NOT_FOUND"


def test_customer_edit_clears_link_and_rematches(env):
    db = env["db"]
    assert db.get(PageRow, env["r1"]).link_status == "auto_exact"
    out = rs.edit_row(db, env["page"], env["r1"], {"customer": "Zubair"}, env["log"], env["store"])
    assert out.customer_link.customer_id is None and out.customer_link.link_status == "unresolved"
    out = rs.edit_row(db, env["page"], env["r1"], {"customer": "ali"}, env["log"], env["store"])
    assert out.customer_link.customer_id == env["ali"] and out.customer_link.link_status == "auto_exact"
    assert [a.actor for a in _actions(db, "page_row.link_customer")][-1] == "system"


def test_correction_failure_becomes_notice_and_edit_stays(env):
    db = env["db"]
    env["store"].delete(env["page"].image_key)
    out = rs.edit_row(db, env["page"], env["r1"], {"item": "Rice"}, env["log"], env["store"])
    assert [n.code for n in out.notices] == ["CORRECTION_LOG_FAILED"]
    assert out.fields.item.current == "Rice"
    assert db.get(PageRow, env["r1"]).item_current == "Rice"
    assert not env["dir"].exists() or list(env["dir"].iterdir()) == []


def test_reject_restore_and_page_status(env):
    db, page = env["db"], env["page"]
    rs.reject_row(db, page, env["r1"])
    assert page.status == "ready_for_review"
    rs.reject_row(db, page, env["r2"])
    assert db.get(Page, page.id).status == "reviewed"
    with pytest.raises(HTTPException) as exc:
        rs.reject_row(db, page, env["r1"])
    assert _code(exc.value) == "ROW_ALREADY_REJECTED"
    with pytest.raises(HTTPException) as exc:
        rs.edit_row(db, page, env["r1"], {"item": "x"}, env["log"], env["store"])
    assert _code(exc.value) == "ROW_ALREADY_REJECTED"
    rs.restore_row(db, page, env["r1"])
    assert db.get(Page, page.id).status == "ready_for_review"
    with pytest.raises(HTTPException) as exc:
        rs.restore_row(db, page, env["r1"])
    assert _code(exc.value) == "ROW_NOT_REJECTED"
    assert len(_actions(db, "page_row.reject")) == 2 and len(_actions(db, "page_row.restore")) == 1


def test_link_and_create_customer_with_alias(env):
    db, page = env["db"], env["page"]
    with pytest.raises(HTTPException) as exc:
        rs.link_customer(db, page, env["r2"], "missing")
    assert _code(exc.value) == "CUSTOMER_NOT_FOUND"
    out = rs.link_customer(db, page, env["r2"], env["ali"], save_alias=True)
    assert out.alias_saved and not out.customer_created and out.row.customer_link.link_status == "shopkeeper"
    assert db.scalar(select(CustomerAlias.alias)) == "Sara"
    assert [a.actor for a in _actions(db, "page_row.link_customer")][-1] == "shopkeeper"

    out = rs.create_customer(db, page, env["r1"], save_alias=True)  # name defaults to written text
    assert out.customer_created and not out.alias_saved
    assert db.get(Customer, out.customer_id).name == "Ali"
    assert not env["dir"].exists()  # link/create write no Correction_Record


def test_confirm_row_creates_entry_and_audits(env):
    db, page = env["db"], env["page"]
    row = db.get(PageRow, env["r1"])
    expected = (row.amount_paisa_current, row.type_current, row.date_current, row.item_current)
    out = rs.confirm_row(db, page, env["r1"])
    assert out.status == "confirmed" and out.entry_id and out.entry_status == "confirmed"
    entry = db.get(Entry, out.entry_id)
    assert entry.source == f"page:{page.id}:row{row.line_number}" and entry.status == "confirmed"
    assert (entry.amount_paisa, entry.entry_type, entry.entry_date, entry.notes) == expected
    assert entry.customer_id == env["ali"]
    assert len(_actions(db, "entry.create")) == 1 and len(_actions(db, "entry.confirm")) == 1
    assert [a.actor for a in _actions(db, "page_row.confirm")] == ["shopkeeper"]
    assert db.get(Page, page.id).status == "ready_for_review"  # r2 still proposed
    with pytest.raises(HTTPException) as exc:
        rs.confirm_row(db, page, env["r1"])
    assert exc.value.status_code == 409 and _code(exc.value) == "ROW_ALREADY_CONFIRMED"


def test_confirm_row_errors_leave_nothing_behind(env):
    db, page = env["db"], env["page"]
    with pytest.raises(HTTPException) as exc:
        rs.confirm_row(db, page, env["r2"])
    assert exc.value.status_code == 422 and _code(exc.value) == "ROW_INCOMPLETE"
    assert "amount_paisa" in exc.value.detail["missing_fields"]

    db.get(Customer, env["ali"]).deleted = True
    db.commit()
    with pytest.raises(HTTPException) as exc:
        rs.confirm_row(db, page, env["r1"])
    assert exc.value.status_code == 404 and _code(exc.value) == "CUSTOMER_NOT_FOUND"
    db.get(Customer, env["ali"]).deleted = False
    db.commit()

    row = db.get(PageRow, env["r1"])
    db.add(Entry(customer_id=env["ali"], amount_paisa=row.amount_paisa_current,
                 entry_type=row.type_current, entry_date=row.date_current,
                 source=f"page:{page.id}:row{row.line_number}", status="confirmed"))
    db.commit()
    audits_before = db.scalar(select(func.count()).select_from(AuditRecord))
    with pytest.raises(HTTPException) as exc:
        rs.confirm_row(db, page, env["r1"])
    assert exc.value.status_code == 409 and _code(exc.value) == "DUPLICATE_ENTRY"
    row = db.get(PageRow, env["r1"])
    assert row.status == "proposed" and row.entry_id is None
    assert db.scalar(select(func.count()).select_from(Entry)) == 1
    assert db.scalar(select(func.count()).select_from(AuditRecord)) == audits_before


def test_confirm_all_confirms_eligible_and_skips_others(env):
    db, page = env["db"], env["page"]
    out = rs.confirm_all(db, page)
    assert out.confirmed == [env["r1"]] and out.confirmed_count == 1
    assert [(s.row_id, s.reason) for s in out.skipped] == [(env["r2"], "ROW_INCOMPLETE")]
    assert out.skipped_count == 1
    again = rs.confirm_all(db, page)
    assert again.confirmed == [] and again.confirmed_count == 0


def test_confirm_all_continues_after_duplicate_and_checks_mismatch(env):
    db, page = env["db"], env["page"]
    row = db.get(PageRow, env["r1"])
    db.add(Entry(customer_id=env["ali"], amount_paisa=row.amount_paisa_current,
                 entry_type=row.type_current, entry_date=row.date_current,
                 source=f"page:{page.id}:row{row.line_number}", status="confirmed"))
    db.commit()
    out = rs.confirm_all(db, page)
    assert out.confirmed == []
    assert {(s.row_id, s.reason) for s in out.skipped} == {
        (env["r1"], "DUPLICATE_ENTRY"), (env["r2"], "ROW_INCOMPLETE")}
    assert db.get(PageRow, env["r1"]).status == "proposed"

    db.get(Page, page.id).arithmetic_mismatch = True
    db.commit()
    with pytest.raises(HTTPException) as exc:
        rs.confirm_all(db, page)
    assert exc.value.status_code == 409 and _code(exc.value) == "TOTAL_MISMATCH_UNACKNOWLEDGED"
    assert rs.confirm_all(db, page, acknowledge_total_mismatch=True).confirmed_count == 0
