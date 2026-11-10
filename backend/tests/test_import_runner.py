"""Runner, drain, recovery and resume in import_service (task 16.3)."""
from __future__ import annotations

import io
from datetime import datetime, timedelta, timezone

import pytest
from fastapi import HTTPException
from ghost_reader import ReadError
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

from app.database import Base
from app.models.audit_report import AuditReportRow
from app.models.customer import Customer
from app.models.entry import Entry
from app.models.import_batch import ImportBatch
from app.models.page import Page
from app.models.page_row import PageRow
from app.services import import_service
from app.services.image_store import LocalImageStore
from app.services.import_service import (
    InlineImportRunner,
    ManualImportRunner,
    ThreadImportRunner,
    claim_next,
    create_batch,
    drain,
    recover,
    resume,
)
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


@pytest.fixture
def env(db, tmp_path):
    store = LocalImageStore(tmp_path / "images")
    sf = sessionmaker(bind=db.get_bind(), expire_on_commit=False)
    return store, sf, tmp_path


def _gateway(script, tmp_path, **settings):
    factory = FakeReaderFactory(script)
    gw = ReaderGateway(factory, RecordingSleeper(), make_settings(tmp_path, **settings))
    return factory, gw


def _batch(db, store, n):
    files = [io.BytesIO(png_bytes(seed=i + 1)) for i in range(n)]
    return create_batch(db, store, files, 2024)


def _statuses(db, batch):
    db.expire_all()
    return [
        p.status
        for p in db.scalars(
            select(Page).where(Page.import_batch_id == batch.id).order_by(Page.page_number)
        )
    ]


def test_drain_reads_in_page_order_and_finalizes(db, env):
    store, sf, tmp = env
    result = _batch(db, store, 3)
    factory, gw = _gateway(
        {PRIMARY: [raw_page([raw_row()]), raw_page([raw_row()]), raw_page([])]}, tmp
    )
    assert drain(sf, store, gw) == 3
    assert _statuses(db, result.batch) == ["ready_for_review", "ready_for_review", "reviewed"]
    assert len(db.scalars(select(AuditReportRow)).all()) == 3  # committed by maybe_finalize
    assert db.scalars(select(Entry)).all() == []
    assert all(r.status == "proposed" for r in db.scalars(select(PageRow)))


def test_reader_failure_keeps_other_pages_and_photo(db, env):
    store, sf, tmp = env
    result = _batch(db, store, 3)
    _, gw = _gateway(
        {PRIMARY: [raw_page([raw_row()]), ReadError(kind="timeout"), raw_page([raw_row()])]},
        tmp,
    )
    drain(sf, store, gw)
    assert _statuses(db, result.batch) == ["ready_for_review", "pending_read", "ready_for_review"]
    bad = db.scalars(select(Page).where(Page.page_number == 2)).one()
    assert bad.last_error_code and store.exists(bad.image_key)
    assert import_service.get_import(db, result.batch.id).status == "completed_with_errors"


def test_missing_image_is_a_failure_and_loop_continues(db, env):
    store, sf, tmp = env
    result = _batch(db, store, 2)
    _, gw = _gateway({PRIMARY: [raw_page([raw_row()])]}, tmp)
    first = db.scalars(select(Page).where(Page.page_number == 1)).one()
    store.delete(first.image_key)
    drain(sf, store, gw)  # must not raise
    assert _statuses(db, result.batch) == ["pending_read", "ready_for_review"]


def test_crash_in_reader_sets_internal_error(db, env):
    store, sf, tmp = env
    result = _batch(db, store, 1)
    _, gw = _gateway({}, tmp)  # unscripted -> AssertionError inside the gateway
    assert drain(sf, store, gw) == 1
    page = db.scalars(select(Page).where(Page.import_batch_id == result.batch.id)).one()
    db.refresh(page)
    assert page.status == "pending_read" and page.last_error_code == "INTERNAL_ERROR"


def test_claim_next_is_conditional_and_ordered(db, env):
    store, sf, _ = env
    first = _batch(db, store, 2)
    claimed = claim_next(sf)
    assert claimed == first.pages[0].id
    assert claim_next(sf) == first.pages[1].id
    assert claim_next(sf) is None
    db.expire_all()
    assert {p.status for p in first.pages} == {"reading"}


def test_recover_requeues_import_pages_and_interrupts_single_pages(db, env):
    store, sf, _ = env
    result = _batch(db, store, 2)
    single = import_service.page_service.store_new_page(
        db,
        store,
        import_service.page_service.inspect_upload(png_bytes(seed=99)),
        year=None,
        page_number=None,
    )
    db.commit()
    for p in result.pages + [single]:
        p.status = "reading"
    db.commit()
    assert recover(sf) == 3
    db.expire_all()
    assert _statuses(db, result.batch) == ["queued", "queued"]
    single = db.get(Page, single.id)
    assert single.status == "pending_read" and single.last_error_code == "READ_INTERRUPTED"


def test_recover_tolerates_missing_schema(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'empty.db'}")
    assert recover(sessionmaker(bind=engine)) == 0
    engine.dispose()


def test_resume_requeues_pending_and_stale_but_not_fresh_reading(db, env):
    store, sf, tmp = env
    result = _batch(db, store, 3)
    now = datetime(2024, 5, 1, 12, 0, tzinfo=timezone.utc)
    p1, p2, p3 = result.pages
    p1.status = "pending_read"
    p2.status, p2.reading_started_at = "reading", now - timedelta(minutes=30)
    p3.status, p3.reading_started_at = "reading", now - timedelta(minutes=1)
    db.commit()
    runner = ManualImportRunner()
    out = resume(db, result.batch.id, lambda: now, runner)
    assert out.status_code == 202 and out.requeued == 2 and runner.kicks == 1
    assert _statuses(db, result.batch) == ["queued", "queued", "reading"]


def test_resume_in_progress_and_nothing_to_do(db, env):
    store, sf, _ = env
    result = _batch(db, store, 1)
    now = datetime.now(timezone.utc)
    runner = ManualImportRunner()
    with pytest.raises(HTTPException) as err:
        resume(db, result.batch.id, lambda: now, runner)
    assert err.value.status_code == 409
    assert err.value.detail["error_code"] == "IMPORT_IN_PROGRESS"
    result.pages[0].status = "reviewed"
    db.commit()
    out = resume(db, result.batch.id, lambda: now, runner)
    assert out.status_code == 200 and out.requeued == 0 and runner.kicks == 0
    with pytest.raises(HTTPException) as missing:
        resume(db, "nope", None, runner)
    assert missing.value.detail["error_code"] == "IMPORT_NOT_FOUND"


def test_inline_runner_drains_on_kick_and_manual_records(db, env):
    store, sf, tmp = env
    result = _batch(db, store, 1)
    _, gw = _gateway({PRIMARY: [raw_page([raw_row()])]}, tmp)
    manual = ManualImportRunner(sf, store, gw)
    manual.kick()
    assert manual.kicks == 1 and _statuses(db, result.batch) == ["queued"]
    InlineImportRunner(sf, store, gw).kick()
    assert _statuses(db, result.batch) == ["ready_for_review"]


def test_thread_runner_reads_every_page_once_without_losing_kicks(tmp_path):
    engine = create_engine(
        f"sqlite:///{tmp_path / 'threads.db'}", connect_args={"timeout": 30}
    )
    Base.metadata.create_all(engine)
    sf = sessionmaker(bind=engine, expire_on_commit=False)
    store = LocalImageStore(tmp_path / "images")
    with sf() as s:
        result = _batch(s, store, 3)
        batch_id = result.batch.id
    factory, gw = _gateway({PRIMARY: [raw_page([raw_row()]) for _ in range(3)]}, tmp_path)
    runner = ThreadImportRunner(sf, store, gw)
    runner.kick()
    runner.kick()
    assert runner.join(30)
    with sf() as s:
        pages = s.scalars(select(Page).where(Page.import_batch_id == batch_id)).all()
        assert [p.status for p in pages] == ["ready_for_review"] * 3
    assert len(factory.calls) == 3
    engine.dispose()
