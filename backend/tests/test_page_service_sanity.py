"""Small sanity checks for services/page_service.py (full coverage is 12.8 to 12.10)."""
import pytest
from fastapi import HTTPException
from ghost_reader.errors import ReadError
from sqlalchemy import func, select

from app.models.audit import AuditRecord
from app.models.customer import Customer
from app.models.entry import Entry
from app.models.page import Page
from app.models.page_row import PageRow
from app.services import page_service as ps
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
    return exc.detail["error_code"] if "error_code" in exc.detail else exc.detail["code"]


def _setup(tmp_path, script):
    settings = make_settings(tmp_path, fallback_model=None)
    factory = FakeReaderFactory(script)
    sleeper = RecordingSleeper()
    return LocalImageStore(settings.page_image_dir), ReaderGateway(factory, sleeper, settings), factory


def _upload(db, store, seed=0):
    prepared = ps.inspect_upload(png_bytes(seed=seed))
    page = ps.store_new_page(db, store, prepared, year=2024, page_number=1)
    db.commit()
    return page


def test_parse_year_and_page_number():
    assert ps.parse_year(None) is None
    assert ps.parse_year("2024") == 2024
    assert ps.parse_page_number("3") == 3
    for bad in ("1899", "2101", "abc", "", "20.5", "۲۰۲۴"):
        with pytest.raises(HTTPException) as exc:
            ps.parse_year(bad)
        assert _code(exc.value) == "INVALID_YEAR"
    for bad in ("0", "-1", "x", ""):
        with pytest.raises(HTTPException) as exc:
            ps.parse_page_number(bad)
        assert _code(exc.value) == "INVALID_PAGE_NUMBER"


def test_inspect_upload_errors():
    for data, code, status in ((b"", "IMAGE_EMPTY", 422), (b"not an image", "IMAGE_UNSUPPORTED_FORMAT", 422)):
        with pytest.raises(HTTPException) as exc:
            ps.inspect_upload(data)
        assert exc.value.status_code == status and _code(exc.value) == code


def test_upload_read_success_creates_rows_and_audits(db, tmp_path):
    rows = [raw_row(customer="Ali"), raw_row(amount_text=None, customer="Sara")]
    store, gateway, factory = _setup(tmp_path, {PRIMARY: [raw_page(rows)]})
    db.add(Customer(name="Ali"))
    db.commit()
    page = _upload(db, store)
    assert page.status == "pending_read"
    page = ps.begin_read(db, page.id)
    assert page.status == "reading"
    outcome = ps.run_read(db, store, gateway, page)
    page = ps.persist_success(db, page, outcome)

    assert page.status == "ready_for_review"
    assert page.model_used == PRIMARY and page.fallback_used is False
    assert page.models_tried == [PRIMARY] and page.read_attempts == 1
    got = db.scalars(select(PageRow).where(PageRow.page_id == page.id).order_by(PageRow.line_number)).all()
    assert [r.line_number for r in got] == [1, 2]
    assert got[0].link_status == "auto_exact" and got[0].customer_id is not None
    assert got[1].amount_paisa_current is None and got[1].amount_paisa_unclear
    assert got[1].amount_paisa_confidence == "low" and got[1].link_status == "unresolved"
    actions = [a.action_type for a in db.scalars(select(AuditRecord)).all()]
    assert actions.count("page.upload") == 1 and actions.count("page.create") == 1
    assert actions.count("page_row.create") == 2 and actions.count("page_row.link_customer") == 1
    assert db.scalar(select(func.count()).select_from(Entry)) == 0
    assert ps.list_pages(db).total == 1
    assert ps.page_read_model(db, page).row_counts["proposed"] == 2


def test_failure_keeps_photo_and_pending_read_then_retry_succeeds(db, tmp_path):
    busy = ReadError("busy", kind="busy")
    store, gateway, _ = _setup(tmp_path, {PRIMARY: [busy, busy, busy, raw_page([raw_row()])]})
    page = _upload(db, store)
    claimed = ps.begin_read(db, page.id)
    failure = ps.run_read(db, store, gateway, claimed)
    assert failure.error_code == "READER_BUSY" and failure.attempts == 3
    page = ps.persist_failure(db, claimed, failure)
    assert page.status == "pending_read" and page.last_error_code == "READER_BUSY"
    assert page.read_attempts == 3 and page.model_used is None
    assert store.exists(page.image_key)
    assert db.scalar(select(func.count()).select_from(PageRow)) == 0
    assert "page.read_failed" in [a.action_type for a in db.scalars(select(AuditRecord)).all()]

    claimed = ps.begin_read(db, page.id)
    outcome = ps.run_read(db, store, gateway, claimed)
    page = ps.persist_success(db, claimed, outcome)
    assert page.status == "ready_for_review" and page.last_error_code is None and page.read_attempts == 4


def test_begin_read_errors_and_zero_row_page(db, tmp_path):
    store, gateway, _ = _setup(tmp_path, {PRIMARY: [raw_page([])]})
    with pytest.raises(HTTPException) as exc:
        ps.begin_read(db, "missing")
    assert _code(exc.value) == "PAGE_NOT_FOUND"
    page = _upload(db, store)
    claimed = ps.begin_read(db, page.id)
    with pytest.raises(HTTPException) as exc:
        ps.begin_read(db, page.id)
    assert _code(exc.value) == "PAGE_READ_IN_PROGRESS"
    page = ps.persist_success(db, claimed, ps.run_read(db, store, gateway, claimed))
    assert page.status == "reviewed"
    with pytest.raises(HTTPException) as exc:
        ps.begin_read(db, page.id)
    assert _code(exc.value) == "PAGE_ALREADY_READ"


def test_duplicate_guard_and_missing_image(db, tmp_path):
    store, gateway, _ = _setup(tmp_path, {})
    page = _upload(db, store)
    with pytest.raises(HTTPException) as exc:
        ps.store_new_page(db, store, ps.inspect_upload(png_bytes(seed=0)), year=None, page_number=None)
    assert exc.value.status_code == 409 and exc.value.detail["page_id"] == page.id
    assert db.scalar(select(func.count()).select_from(Page)) == 1
    again = ps.store_new_page(
        db, store, ps.inspect_upload(png_bytes(seed=0)), year=None, page_number=None, allow_duplicate=True
    )
    db.commit()
    assert again.id != page.id

    store.delete(page.image_key)
    claimed = ps.begin_read(db, page.id)
    failure = ps.run_read(db, store, gateway, claimed)
    assert failure.error_code == "PAGE_IMAGE_MISSING" and failure.http_status == 404
    assert ps.persist_failure(db, claimed, failure).status == "pending_read"


def test_unexpected_exception_resets_page(db, tmp_path):
    store, _, _ = _setup(tmp_path, {})

    class Boom:
        def read(self, *a, **k):
            raise RuntimeError("boom")

    page = _upload(db, store)
    claimed = ps.begin_read(db, page.id)
    with pytest.raises(RuntimeError):
        ps.run_read(db, store, Boom(), claimed)
    fresh = db.get(Page, page.id, populate_existing=True)
    assert fresh.status == "pending_read" and fresh.last_error_code == "INTERNAL_ERROR"
