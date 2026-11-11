"""Reminder service flow tests. Task 9.1 covers ``draft``; later tasks append."""
from __future__ import annotations

import json
from datetime import date

import pytest
from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError

from app.models.audit import AuditRecord
from app.models.customer import Customer
from app.models.entry import Entry
from app.models.reminder import Reminder
from app.models.reminder_settings import ReminderSettings
from app.reminders import reminder_service
from app.reminders.reminder_service import draft
from app.schemas.reminder import DraftBody
from tests.helpers.pages import make_page_with_row

TODAY = date(2026, 10, 10)


def _customer(db, name="Ahmed", deleted=False) -> Customer:
    c = Customer(name=name, deleted=deleted)
    db.add(c)
    db.commit()
    return c


def _entry(db, customer, amount, kind="udhaar", day="2026-10-03", source="manual"):
    e = Entry(
        customer_id=customer.id, amount_paisa=amount, entry_type=kind,
        entry_date=day, status="confirmed", deleted=False, source=source,
    )
    db.add(e)
    db.commit()
    return e


def _body(customer_id, language="roman_urdu", **kw) -> DraftBody:
    return DraftBody(customer_id=customer_id, language=language, **kw)


def _code(exc: HTTPException) -> str:
    return exc.detail["error_code"]


def _count(db, model) -> int:
    return db.scalar(select(func.count()).select_from(model))


def _expect(db, store, body, code, status):
    with pytest.raises(HTTPException) as ei:
        draft(db, store, TODAY, body)
    assert _code(ei.value) == code
    assert ei.value.status_code == status
    return ei.value


# --- precedence --------------------------------------------------------------
def test_precedence_invalid_request_beats_everything(db, image_store):
    # missing customer_id AND bad language AND (nothing else matters)
    _expect(db, image_store, DraftBody(language="klingon"), "INVALID_REQUEST", 422)
    _expect(db, image_store, _body("x", include_proof_note="yes"), "INVALID_REQUEST", 422)
    _expect(db, image_store, _body("x", shop_name="   "), "INVALID_REQUEST", 422)
    _expect(db, image_store, _body("x", shop_name="a" * 101), "INVALID_REQUEST", 422)


def test_precedence_language_beats_customer(db, image_store):
    _expect(db, image_store, _body("missing", language="english"), "INVALID_LANGUAGE", 422)
    _expect(db, image_store, DraftBody(customer_id="missing"), "INVALID_LANGUAGE", 422)


def test_precedence_customer_not_found_beats_state(db, image_store):
    _expect(db, image_store, _body("missing"), "CUSTOMER_NOT_FOUND", 404)
    gone = _customer(db, deleted=True)
    _entry(db, gone, 1000)
    _expect(db, image_store, _body(gone.id), "CUSTOMER_NOT_FOUND", 404)


def test_precedence_do_not_remind_beats_no_balance(db, image_store):
    c = _customer(db)  # no balance at all
    db.add(ReminderSettings(customer_id=c.id, do_not_remind=True))
    db.commit()
    _expect(db, image_store, _body(c.id), "CUSTOMER_DO_NOT_REMIND", 409)


def test_precedence_no_balance_beats_open_draft(db, image_store):
    c = _customer(db)
    e = _entry(db, c, 1000)
    first = draft(db, image_store, TODAY, _body(c.id))
    _entry(db, c, 1000, kind="jama", day="2026-10-04")  # fully paid now
    err = _expect(db, image_store, _body(c.id), "NO_BALANCE_DUE", 409)
    assert "reminder_id" not in err.detail
    assert first.status == "draft" and e.id


def test_zero_and_negative_balance(db, image_store):
    c = _customer(db)
    _expect(db, image_store, _body(c.id), "NO_BALANCE_DUE", 409)
    _entry(db, c, 500, kind="jama")
    _expect(db, image_store, _body(c.id), "NO_BALANCE_DUE", 409)
    assert _count(db, Reminder) == 0


def test_draft_already_open_carries_reminder_id(db, image_store):
    c = _customer(db)
    _entry(db, c, 1000)
    first = draft(db, image_store, TODAY, _body(c.id))
    err = _expect(db, image_store, _body(c.id), "DRAFT_ALREADY_OPEN", 409)
    assert err.detail["reminder_id"] == first.id
    assert _count(db, Reminder) == 1


def test_money_field_in_body_is_validation_error(db, image_store):
    c = _customer(db)
    _entry(db, c, 1000)
    body = DraftBody(customer_id=c.id, language="urdu", balance_paisa=12.5)
    _expect(db, image_store, body, "VALIDATION_ERROR", 422)
    assert _count(db, Reminder) == 0


# --- success values ----------------------------------------------------------
def test_snapshot_equals_ledger_values(db, image_store):
    c = _customer(db)
    _entry(db, c, 300000, day="2026-10-03")
    _entry(db, c, 175000, day="2026-10-06")
    _entry(db, c, 350000, kind="jama", day="2026-10-07")  # pays oldest + 50000 of next
    r = draft(db, image_store, TODAY, _body(c.id))
    assert r.status == "draft"
    assert r.balance_paisa == 125000
    # FIFO: jama 350000 covers the 300000 udhaar and part of the second.
    assert r.oldest_unpaid_date == "2026-10-06"
    assert r.days_overdue == 4
    assert r.share_link is None and r.approved_at is None
    assert "Rs. 1,250" in r.message_text
    assert "6 October 2026" in r.message_text
    assert r.oldest_unpaid_entry_id


def test_days_overdue_zero_for_debt_today(db, image_store):
    c = _customer(db)
    _entry(db, c, 1000, day=TODAY.isoformat())
    assert draft(db, image_store, TODAY, _body(c.id)).days_overdue == 0


def test_shop_name_trimmed_and_stored(db, image_store):
    c = _customer(db)
    _entry(db, c, 1000)
    r = draft(db, image_store, TODAY, _body(c.id, shop_name="  Bismillah Store  "))
    assert r.shop_name == "Bismillah Store"
    assert r.message_text.rstrip().endswith("Bismillah Store")
    assert "  Bismillah" not in r.message_text


# --- variants V1..V4 ---------------------------------------------------------
PROOF_ROMAN = "Hawale ke liye hamare khate ke safhe ki tasveer saath shamil hai."
PROOF_URDU = "حوالے کے لیے ہمارے کھاتے کے صفحے کی تصویر ساتھ شامل ہے۔"


@pytest.mark.parametrize("language,proof_sentence", [("roman_urdu", PROOF_ROMAN), ("urdu", PROOF_URDU)])
@pytest.mark.parametrize("shop", [None, "Bismillah Kiryana Store"])
@pytest.mark.parametrize("with_page", [False, True])
def test_message_variants(db, image_store, language, proof_sentence, shop, with_page):
    c = _customer(db)
    source = "manual"
    if with_page:
        source = make_page_with_row(db, image_store, "png").source
    _entry(db, c, 125000, source=source)
    r = draft(db, image_store, TODAY, _body(c.id, language=language, shop_name=shop))
    assert (proof_sentence in r.message_text) is with_page
    if shop:
        # Urdu text wraps a Latin shop name in directional isolates.
        assert r.message_text.rstrip("\u2069").endswith(shop)
    else:
        assert "Store" not in r.message_text
    assert r.language == language


def test_include_proof_note_false_omits_sentence_but_keeps_proof(db, image_store):
    c = _customer(db)
    page = make_page_with_row(db, image_store, "png")
    _entry(db, c, 1000, source=page.source)
    r = draft(db, image_store, TODAY, _body(c.id, include_proof_note=False))
    assert PROOF_ROMAN not in r.message_text
    assert r.include_proof_note is False
    assert r.proof_available is True
    assert r.proof_filename == "reminder-ahmed-proof.png"


# --- proof fields ------------------------------------------------------------
def test_proof_fields_with_page_source(db, image_store):
    c = _customer(db, name="Ahmed Ali")
    page = make_page_with_row(db, image_store, "jpeg")
    e = _entry(db, c, 1000, source=page.source)
    r = draft(db, image_store, TODAY, _body(c.id))
    assert r.proof_available is True
    assert r.proof_filename == "reminder-ahmed-ali-proof.png"
    assert r.proof_source == page.source
    assert r.oldest_unpaid_entry_id == e.id


@pytest.mark.parametrize("source", ["manual", "page:nope:row1", "garbage"])
def test_proof_fields_without_crop(db, image_store, source):
    c = _customer(db)
    _entry(db, c, 1000, source=source)
    r = draft(db, image_store, TODAY, _body(c.id))
    assert r.proof_available is False
    assert r.proof_filename is None
    assert r.proof_source == source


def test_proof_missing_image_means_no_proof(db, image_store):
    c = _customer(db)
    page = make_page_with_row(db, image_store, "png", store_image=False)
    _entry(db, c, 1000, source=page.source)
    r = draft(db, image_store, TODAY, _body(c.id))
    assert r.proof_available is False and r.proof_filename is None


# --- audit and side effects --------------------------------------------------
def test_exactly_one_draft_audit(db, image_store):
    c = _customer(db)
    _entry(db, c, 1000)
    r = draft(db, image_store, TODAY, _body(c.id))
    rows = db.scalars(select(AuditRecord).where(AuditRecord.action_type == "reminder.draft")).all()
    assert len(rows) == 1
    a = rows[0]
    assert (a.record_type, a.actor, a.record_id) == ("reminder", "shopkeeper", r.id)
    assert a.snapshot_before is None
    after = json.loads(a.snapshot_after)
    assert after["status"] == "draft" and after["message_text"] == r.message_text
    assert "share_link" not in after


def test_draft_changes_no_entry_or_customer(db, image_store):
    c = _customer(db)
    _entry(db, c, 1000)
    before = [(e.id, e.amount_paisa, e.status, e.deleted) for e in db.scalars(select(Entry))]
    name = c.name
    draft(db, image_store, TODAY, _body(c.id))
    after = [(e.id, e.amount_paisa, e.status, e.deleted) for e in db.scalars(select(Entry))]
    assert before == after
    assert db.get(Customer, c.id).name == name


def test_audit_failure_rolls_back_draft(db, image_store, monkeypatch):
    c = _customer(db)
    _entry(db, c, 1000)

    def boom(*a, **k):
        raise SQLAlchemyError("secret customer value Ahmed")

    monkeypatch.setattr(reminder_service, "write_audit", boom)
    with pytest.raises(HTTPException) as ei:
        draft(db, image_store, TODAY, _body(c.id))
    assert ei.value.status_code == 500
    assert _code(ei.value) == "INTERNAL_ERROR"
    assert "secret" not in json.dumps(ei.value.detail)
    assert _count(db, Reminder) == 0
    assert _count(db, AuditRecord) == 0
    monkeypatch.undo()
    # The customer can still draft afterwards.
    assert draft(db, image_store, TODAY, _body(c.id)).status == "draft"


# --- edit and discard (task 9.2) ---------------------------------------------
from app.reminders.reminder_service import discard, edit  # noqa: E402
from app.schemas.reminder import EditBody  # noqa: E402


def _drafted(db, image_store):
    c = _customer(db)
    _entry(db, c, 125000)
    return c, draft(db, image_store, TODAY, _body(c.id))


def _audits(db, action):
    return db.scalars(select(AuditRecord).where(AuditRecord.action_type == action)).all()


def _raises(fn, code, status):
    with pytest.raises(HTTPException) as ei:
        fn()
    assert _code(ei.value) == code and ei.value.status_code == status


def test_edit_stores_text_exactly(db, image_store):
    _, r = _drafted(db, image_store)
    text = "  salam\n\nباقی  \n"
    out = edit(db, r.id, EditBody(message_text=text))
    assert out.message_text == text
    assert db.get(Reminder, r.id).message_text == text
    rows = _audits(db, "reminder.edit")
    assert len(rows) == 1
    a = rows[0]
    assert (a.record_type, a.actor, a.record_id) == ("reminder", "shopkeeper", r.id)
    assert json.loads(a.snapshot_after) == {"message_text": text}
    assert "Rs. 1,250" in json.loads(a.snapshot_before)["message_text"]


def test_edit_same_text_writes_nothing(db, image_store):
    _, r = _drafted(db, image_store)
    edit(db, r.id, EditBody(message_text=r.message_text))
    assert _audits(db, "reminder.edit") == []


def test_edit_invalid_text_keeps_text(db, image_store):
    _, r = _drafted(db, image_store)
    original = r.message_text
    for bad in ["", "   \n", "a" * 1001, None, 5]:
        _raises(lambda b=bad: edit(db, r.id, EditBody(message_text=b)),
                "MESSAGE_TEXT_INVALID", 422)
    _raises(lambda: edit(db, r.id, EditBody()), "MESSAGE_TEXT_INVALID", 422)
    assert db.get(Reminder, r.id).message_text == original
    assert _audits(db, "reminder.edit") == []
    assert edit(db, r.id, EditBody(message_text="a" * 1000)).message_text == "a" * 1000


def test_edit_order_not_found_then_not_draft_then_invalid(db, image_store):
    _raises(lambda: edit(db, "nope", EditBody(message_text="")), "REMINDER_NOT_FOUND", 404)
    _, r = _drafted(db, image_store)
    discard(db, r.id)
    # Invalid text too, but NOT_DRAFT wins.
    _raises(lambda: edit(db, r.id, EditBody(message_text="")), "REMINDER_NOT_DRAFT", 409)


def test_edit_rolls_back_when_audit_fails(db, image_store, monkeypatch):
    _, r = _drafted(db, image_store)
    original = r.message_text

    def boom(*a, **k):
        raise SQLAlchemyError("secret")

    monkeypatch.setattr(reminder_service, "write_audit", boom)
    with pytest.raises(HTTPException) as ei:
        edit(db, r.id, EditBody(message_text="new"))
    assert _code(ei.value) == "INTERNAL_ERROR"
    monkeypatch.undo()
    assert db.get(Reminder, r.id).message_text == original


def test_discard_sets_status_and_audits_once(db, image_store):
    _, r = _drafted(db, image_store)
    out = discard(db, r.id)
    assert out.status == "discarded" and out.share_link is None
    rows = _audits(db, "reminder.discard")
    assert len(rows) == 1
    assert (rows[0].actor, rows[0].record_type) == ("shopkeeper", "reminder")
    assert json.loads(rows[0].snapshot_before)["status"] == "draft"
    assert json.loads(rows[0].snapshot_after)["status"] == "discarded"


def test_discard_frees_customer_for_new_draft(db, image_store):
    c, r = _drafted(db, image_store)
    discard(db, r.id)
    assert draft(db, image_store, TODAY, _body(c.id)).id != r.id


def test_non_draft_edit_discard_conflict_without_audit(db, image_store):
    _, r = _drafted(db, image_store)
    discard(db, r.id)
    before = _count(db, AuditRecord)
    _raises(lambda: discard(db, r.id), "REMINDER_NOT_DRAFT", 409)
    _raises(lambda: edit(db, r.id, EditBody(message_text="x")), "REMINDER_NOT_DRAFT", 409)
    # An approved reminder is also not editable or discardable.
    db.get(Reminder, r.id).status = "approved"
    db.get(Reminder, r.id).share_link = "https://wa.me/?text=x"
    from datetime import datetime, timezone
    db.get(Reminder, r.id).approved_at = datetime.now(timezone.utc)
    db.commit()
    _raises(lambda: discard(db, r.id), "REMINDER_NOT_DRAFT", 409)
    _raises(lambda: edit(db, r.id, EditBody(message_text="x")), "REMINDER_NOT_DRAFT", 409)
    assert _count(db, AuditRecord) == before


def test_missing_id_not_found_without_audit(db, image_store):
    _raises(lambda: discard(db, "nope"), "REMINDER_NOT_FOUND", 404)
    assert _count(db, AuditRecord) == 0


def test_discard_rolls_back_when_audit_fails(db, image_store, monkeypatch):
    _, r = _drafted(db, image_store)

    def boom(*a, **k):
        raise SQLAlchemyError("secret")

    monkeypatch.setattr(reminder_service, "write_audit", boom)
    with pytest.raises(HTTPException):
        discard(db, r.id)
    monkeypatch.undo()
    assert db.get(Reminder, r.id).status == "draft"


# --- approve (task 9.3) ------------------------------------------------------
from datetime import datetime  # noqa: E402
from urllib.parse import parse_qs, urlsplit  # noqa: E402

from app.reminders.reminder_service import approve  # noqa: E402
from app.reminders.repository import ReminderRepository  # noqa: E402


def _set_dnr(db, customer, value=True, phone=None):
    row = db.get(ReminderSettings, customer.id)
    if row is None:
        row = ReminderSettings(customer_id=customer.id, do_not_remind=value, phone=phone)
        db.add(row)
    else:
        row.do_not_remind = value
        row.phone = phone if phone is not None else row.phone
    db.commit()


def _err(fn):
    with pytest.raises(HTTPException) as ei:
        fn()
    return ei.value


def test_approve_success_sets_link_status_and_audit(db, image_store):
    c, r = _drafted(db, image_store)
    _set_dnr(db, c, False, phone="923001234567")
    out = approve(db, TODAY, r.id)
    assert out.status == "approved"
    assert out.share_link.startswith("https://wa.me/923001234567?text=")
    text = parse_qs(urlsplit(out.share_link).query)["text"][0]
    assert text == r.message_text
    assert isinstance(out.approved_at, datetime)
    rows = _audits(db, "reminder.approve")
    assert len(rows) == 1
    a = rows[0]
    assert (a.record_type, a.actor, a.record_id) == ("reminder", "shopkeeper", r.id)
    assert json.loads(a.snapshot_before)["status"] == "draft"
    after = json.loads(a.snapshot_after)
    assert after["status"] == "approved" and after["approved_at"]
    assert "share_link" not in after and "923001234567" not in a.snapshot_after


def test_approve_without_phone_uses_numberless_link(db, image_store):
    _, r = _drafted(db, image_store)
    assert approve(db, TODAY, r.id).share_link.startswith("https://wa.me/?text=")


def test_approve_uses_phone_present_at_approval_time(db, image_store):
    c, r = _drafted(db, image_store)
    _set_dnr(db, c, False, phone="923009999999")  # added after drafting
    assert "wa.me/923009999999?" in approve(db, TODAY, r.id).share_link


def test_approve_uses_edited_text(db, image_store):
    _, r = _drafted(db, image_store)
    edit(db, r.id, EditBody(message_text="Salam & baqi = 100%\nshukriya"))
    out = approve(db, TODAY, r.id)
    assert parse_qs(urlsplit(out.share_link).query)["text"][0] == "Salam & baqi = 100%\nshukriya"


def test_approve_precedence(db, image_store):
    _raises(lambda: approve(db, TODAY, "nope"), "REMINDER_NOT_FOUND", 404)

    # NOT_DRAFT beats customer problems.
    c, r = _drafted(db, image_store)
    discard(db, r.id)
    c.deleted = True
    db.commit()
    _raises(lambda: approve(db, TODAY, r.id), "REMINDER_NOT_DRAFT", 409)

    # CUSTOMER_NOT_FOUND beats DNR and stale.
    c2 = _customer(db, name="Bilal")
    _entry(db, c2, 1000)
    r2 = draft(db, image_store, TODAY, _body(c2.id))
    _set_dnr(db, c2, True)
    _entry(db, c2, 500)  # stale as well
    c2.deleted = True
    db.commit()
    _raises(lambda: approve(db, TODAY, r2.id), "CUSTOMER_NOT_FOUND", 404)

    # DNR beats stale.
    c3 = _customer(db, name="Chand")
    _entry(db, c3, 1000)
    r3 = draft(db, image_store, TODAY, _body(c3.id))
    _entry(db, c3, 500)
    _set_dnr(db, c3, True)
    _raises(lambda: approve(db, TODAY, r3.id), "CUSTOMER_DO_NOT_REMIND", 409)
    assert db.get(Reminder, r3.id).status == "draft"
    assert db.get(Reminder, r3.id).share_link is None
    assert _audits(db, "reminder.approve") == []


def test_approve_stale_balance_returns_current_balance(db, image_store):
    c, r = _drafted(db, image_store)  # 125000
    _entry(db, c, 5000, day="2026-10-08")
    err = _err(lambda: approve(db, TODAY, r.id))
    assert (err.status_code, _code(err)) == (409, "REMINDER_STALE")
    assert err.detail["balance_paisa"] == 130000
    got = db.get(Reminder, r.id)
    assert got.status == "draft" and got.share_link is None and got.approved_at is None
    assert _audits(db, "reminder.approve") == []


def test_approve_stale_when_only_oldest_date_changes(db, image_store):
    c, r = _drafted(db, image_store)  # udhaar 125000 on 2026-10-03
    # Same balance, but an earlier udhaar plus an equal jama moves nothing...
    # so instead pay 100 and add 100: balance same, oldest still 10-03 -> not stale.
    _entry(db, c, 100, kind="jama", day="2026-10-04")
    _entry(db, c, 100, day="2026-10-05")
    assert approve(db, TODAY, r.id).status == "approved"

    c2 = _customer(db, name="Dawood")
    _entry(db, c2, 1000, day="2026-10-03")
    _entry(db, c2, 1000, day="2026-10-06")
    r2 = draft(db, image_store, TODAY, _body(c2.id))
    assert r2.oldest_unpaid_date == "2026-10-03"
    # Pay exactly the first debt and add a new one of the same size as the paid amount:
    # balance stays 2000 but the oldest unpaid date moves to 10-06.
    _entry(db, c2, 1000, kind="jama", day="2026-10-07")
    _entry(db, c2, 1000, day="2026-10-08")
    err = _err(lambda: approve(db, TODAY, r2.id))
    assert _code(err) == "REMINDER_STALE" and err.detail["balance_paisa"] == 2000


def test_approve_stale_when_balance_cleared(db, image_store):
    c, r = _drafted(db, image_store)
    _entry(db, c, 125000, kind="jama", day="2026-10-04")
    err = _err(lambda: approve(db, TODAY, r.id))
    assert _code(err) == "REMINDER_STALE" and err.detail["balance_paisa"] == 0


def test_second_approve_is_not_draft(db, image_store):
    _, r = _drafted(db, image_store)
    first = approve(db, TODAY, r.id)
    link = first.share_link
    _raises(lambda: approve(db, TODAY, r.id), "REMINDER_NOT_DRAFT", 409)
    assert len(_audits(db, "reminder.approve")) == 1
    assert db.get(Reminder, r.id).share_link == link


def test_approved_reminder_unchanged_by_later_balance_change(db, image_store):
    c, r = _drafted(db, image_store)
    out = approve(db, TODAY, r.id)
    snap = (out.message_text, out.balance_paisa, out.oldest_unpaid_date,
            out.days_overdue, out.share_link, out.approved_at)
    _entry(db, c, 9999)
    _entry(db, c, 125000, kind="jama", day="2026-10-04")
    _set_dnr(db, c, True)
    got = db.get(Reminder, r.id)
    assert (got.message_text, got.balance_paisa, got.oldest_unpaid_date,
            got.days_overdue, got.share_link, got.approved_at) == snap
    assert got.status == "approved"


def test_approve_rolls_back_when_audit_fails(db, image_store, monkeypatch):
    _, r = _drafted(db, image_store)

    def boom(*a, **k):
        raise SQLAlchemyError("secret Ahmed 923001234567")

    monkeypatch.setattr(reminder_service, "write_audit", boom)
    err = _err(lambda: approve(db, TODAY, r.id))
    assert (err.status_code, _code(err)) == (500, "INTERNAL_ERROR")
    assert "secret" not in json.dumps(err.detail)
    monkeypatch.undo()
    got = db.get(Reminder, r.id)
    assert got.status == "draft" and got.share_link is None and got.approved_at is None
    assert _audits(db, "reminder.approve") == []
    assert approve(db, TODAY, r.id).status == "approved"


def test_lost_race_is_not_draft(db, image_store, monkeypatch):
    _, r = _drafted(db, image_store)
    monkeypatch.setattr(
        ReminderRepository, "approve_if_draft", lambda self, *a, **k: False
    )
    _raises(lambda: approve(db, TODAY, r.id), "REMINDER_NOT_DRAFT", 409)
    assert _audits(db, "reminder.approve") == []
    monkeypatch.undo()
    assert db.get(Reminder, r.id).status == "draft"


def test_approve_changes_no_entries(db, image_store):
    c, r = _drafted(db, image_store)
    before = [(e.id, e.amount_paisa, e.status, e.deleted) for e in db.scalars(select(Entry))]
    approve(db, TODAY, r.id)
    after = [(e.id, e.amount_paisa, e.status, e.deleted) for e in db.scalars(select(Entry))]
    assert before == after


def test_no_bulk_or_scheduled_approve_in_service():
    public = {n for n in dir(reminder_service) if not n.startswith("_")}
    assert not {n for n in public if "bulk" in n.lower() or "approve_all" in n.lower()}
    import inspect
    assert list(inspect.signature(approve).parameters) == ["db", "today", "reminder_id"]


# --- read: get and list ------------------------------------------------------
from datetime import timedelta  # noqa: E402

from app.dependencies import Pagination  # noqa: E402
from app.reminders.reminder_service import get as get_reminder  # noqa: E402
from app.reminders.reminder_service import list_reminders  # noqa: E402


def _make(db, image_store, name, created=None, status="draft"):
    c = _customer(db, name)
    _entry(db, c, 100000)
    r = draft(db, image_store, TODAY, _body(c.id))
    if created is not None:
        r.created_at = created
    if status == "discarded":
        r.status = "discarded"
    db.commit()
    return c, r


def test_get_returns_customer_name_and_share_object(db, image_store):
    c, r = _drafted(db, image_store)
    view = get_reminder(db, r.id)
    assert view.reminder_id == r.id
    assert view.customer_name == "Ahmed"
    assert view.status == "draft"
    assert view.share_link is None and view.share.share_text is None
    approve(db, TODAY, r.id)
    view = get_reminder(db, r.id)
    assert view.share.share_link == view.share_link
    assert view.share.share_text == view.message_text
    assert view.delivery == "manual_share"


def test_get_missing_is_not_found(db):
    _raises(lambda: get_reminder(db, "nope"), "REMINDER_NOT_FOUND", 404)


def test_renamed_customer_keeps_stored_proof_filename(db, image_store, tmp_path):
    c = _customer(db, "Ahmed")
    page = make_page_with_row(db, image_store, "png")
    _entry(db, c, 125000, source=page.source)
    r = draft(db, image_store, TODAY, _body(c.id))
    stored = r.proof_filename
    c.name = "Zubair Khan"
    db.commit()
    view = get_reminder(db, r.id)
    assert view.customer_name == "Zubair Khan"
    assert view.proof_filename == stored


def test_list_orders_newest_first_with_id_tiebreak(db, image_store):
    t = datetime(2026, 10, 1, 12, 0, 0)
    _, a = _make(db, image_store, "A", created=t)
    _, b = _make(db, image_store, "B", created=t)
    _, c = _make(db, image_store, "C", created=t + timedelta(hours=1))
    page = list_reminders(db, None, None, Pagination(limit=50, offset=0))
    ids = [i.reminder_id for i in page.items]
    assert ids[0] == c.id
    assert ids[1:] == sorted([a.id, b.id], reverse=True)
    assert page.total == 3


def test_list_filters_by_status_and_customer(db, image_store):
    ca, a = _make(db, image_store, "A")
    _, b = _make(db, image_store, "B", status="discarded")
    page = list_reminders(db, "draft", None, Pagination(50, 0))
    assert [i.reminder_id for i in page.items] == [a.id]
    page = list_reminders(db, "discarded", None, Pagination(50, 0))
    assert [i.reminder_id for i in page.items] == [b.id]
    page = list_reminders(db, None, ca.id, Pagination(50, 0))
    assert [i.reminder_id for i in page.items] == [a.id] and page.items[0].customer_name == "A"


def test_list_invalid_status(db):
    _raises(lambda: list_reminders(db, "sent", None, Pagination(50, 0)), "INVALID_STATUS", 422)


def test_list_pagination_slices_with_full_total(db, image_store):
    for n in ("A", "B", "C"):
        _make(db, image_store, n)
    page = list_reminders(db, None, None, Pagination(limit=2, offset=1))
    assert (page.total, page.limit, page.offset, len(page.items)) == (3, 2, 1, 2)
    empty = list_reminders(db, None, None, Pagination(limit=2, offset=5))
    assert empty.items == [] and empty.total == 3
