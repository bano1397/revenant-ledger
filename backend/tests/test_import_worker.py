"""Worker, recovery and the real thread runner (task 16.8).

Validates: Requirements 5.9, 5.10, 5.14, 5.20
"""
from __future__ import annotations

import io
from datetime import datetime, timedelta, timezone

import pytest
from ghost_reader import ReadError
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker

from app.config import STALE_READING_MINUTES
from app.database import Base
from app.models.page import Page
from app.services import import_service, page_service
from app.services.image_store import LocalImageStore
from app.services.import_service import (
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


class SteppingClock:
    """Returns a fixed start, then advances by ``step`` on every call."""

    def __init__(self, start: datetime, step: timedelta) -> None:
        self.now = start
        self.step = step

    def __call__(self) -> datetime:
        value = self.now
        self.now += self.step
        return value


def _gateway(script, tmp_path):
    factory = FakeReaderFactory(script)
    return factory, ReaderGateway(factory, RecordingSleeper(), make_settings(tmp_path))


def _batch(db, store, n):
    files = [io.BytesIO(png_bytes(seed=i + 1)) for i in range(n)]
    return create_batch(db, store, files, 2024)


@pytest.fixture
def env(db, tmp_path):
    store = LocalImageStore(tmp_path / "images")
    sf = sessionmaker(bind=db.get_bind(), expire_on_commit=False)
    return store, sf, tmp_path


def _status_map(db, batch):
    db.expire_all()
    return {
        p.page_number: p
        for p in db.scalars(select(Page).where(Page.import_batch_id == batch.id))
    }


def test_recover_turns_reading_pages_into_queued_and_pending_read(db, env):
    store, sf, _ = env
    result = _batch(db, store, 2)
    single = page_service.store_new_page(
        db, store, page_service.inspect_upload(png_bytes(seed=77)), year=None, page_number=None
    )
    db.commit()
    for p in [*result.pages, single]:
        p.status = "reading"
    db.commit()

    assert recover(sf) == 3

    db.expire_all()
    pages = _status_map(db, result.batch)
    assert {p.status for p in pages.values()} == {"queued"}
    assert all(p.reading_started_at is None for p in pages.values())
    single = db.get(Page, single.id)
    assert single.status == "pending_read"
    assert single.last_error_code == "READ_INTERRUPTED"


def test_claim_next_second_claim_of_same_page_fails(db, env):
    """A competitor claims the Page between our SELECT and UPDATE."""
    store, sf, _ = env
    result = _batch(db, store, 2)
    first, second = result.pages
    stolen: list[str] = []

    class RacingSession(Session):
        def execute(self, statement, *args, **kwargs):
            if not stolen and statement.is_update:
                stolen.append(first.id)
                with sessionmaker(bind=self.get_bind())() as other:
                    assert claim_next(lambda: other) == first.id
            return super().execute(statement, *args, **kwargs)

    racing = sessionmaker(bind=db.get_bind(), class_=RacingSession, expire_on_commit=False)
    claimed = claim_next(racing)

    assert stolen == [first.id]
    assert claimed == second.id  # the lost claim moved on to the next queued Page
    pages = _status_map(db, result.batch)
    assert [pages[1].status, pages[2].status] == ["reading", "reading"]
    assert claim_next(sf) is None


def test_drain_never_raises_when_claim_fails(env, monkeypatch):
    store, sf, tmp = env
    _, gw = _gateway({}, tmp)

    def boom(*_a, **_k):
        raise RuntimeError("database is gone")

    monkeypatch.setattr(import_service, "claim_next", boom)
    assert drain(sf, store, gw) == 0


def test_drain_resets_page_on_unexpected_exception_and_continues(db, env, monkeypatch):
    store, sf, tmp = env
    result = _batch(db, store, 2)
    factory, gw = _gateway({PRIMARY: [raw_page([raw_row()])]}, tmp)
    real = import_service._process_page
    calls: list[str] = []

    def flaky(session_factory, st, gateway, clock, page_id):
        calls.append(page_id)
        if len(calls) == 1:
            raise RuntimeError("unexpected")
        return real(session_factory, st, gateway, clock, page_id)

    monkeypatch.setattr(import_service, "_process_page", flaky)
    assert drain(sf, store, gw) == 2  # does not raise

    pages = _status_map(db, result.batch)
    assert pages[1].status == "pending_read"
    assert pages[1].last_error_code == "INTERNAL_ERROR"
    assert pages[2].status == "ready_for_review"
    assert import_service.get_import(db, result.batch.id).status == "completed_with_errors"


def test_drain_survives_reset_failure_too(db, env, monkeypatch):
    store, sf, tmp = env
    _batch(db, store, 1)
    _, gw = _gateway({}, tmp)

    def boom(*_a, **_k):
        raise RuntimeError("x")

    monkeypatch.setattr(import_service, "_process_page", boom)
    monkeypatch.setattr(page_service, "_revert_claim", boom)
    assert drain(sf, store, gw) == 1


def test_stale_reading_with_stepping_clock(db, env):
    store, sf, _ = env
    result = _batch(db, store, 1)
    start = datetime(2024, 5, 1, 12, 0, tzinfo=timezone.utc)
    clock = SteppingClock(start, timedelta(minutes=STALE_READING_MINUTES - 1))
    runner = ManualImportRunner()

    assert claim_next(sf, clock) == result.pages[0].id  # reading_started_at = start
    # resume reads the clock once: start + 9 min is within the window -> still busy
    with pytest.raises(Exception) as err:
        resume(db, result.batch.id, clock, runner)
    assert err.value.detail["error_code"] == "IMPORT_IN_PROGRESS"
    assert runner.kicks == 0

    # next tick: start + 18 min is past the cutoff -> requeued
    out = resume(db, result.batch.id, clock, runner)
    assert out.status_code == 202 and out.requeued == 1 and runner.kicks == 1
    assert _status_map(db, result.batch)[1].status == "queued"


def test_thread_runner_kicked_twice_reads_every_page_exactly_once(tmp_path):
    engine = create_engine(
        f"sqlite:///{tmp_path / 'worker.db'}", connect_args={"timeout": 30}
    )
    Base.metadata.create_all(engine)
    sf = sessionmaker(bind=engine, expire_on_commit=False)
    store = LocalImageStore(tmp_path / "images")
    with sf() as s:
        result = _batch(s, store, 4)
        batch_id = result.batch.id
    script = [raw_page([raw_row()]), ReadError(kind="timeout"), raw_page([]), raw_page([raw_row()])]
    factory, gw = _gateway({PRIMARY: script}, tmp_path)

    runner = ThreadImportRunner(sf, store, gw)
    runner.kick()
    runner.kick()  # arrives while the first loop runs, or starts a fresh one
    assert runner.join(30)

    with sf() as s:
        pages = s.scalars(
            select(Page).where(Page.import_batch_id == batch_id).order_by(Page.page_number)
        ).all()
        # no page is left queued/reading: no kick was lost
        assert [p.status for p in pages] == [
            "ready_for_review", "pending_read", "reviewed", "ready_for_review",
        ]
    # every page read exactly once (the failed one is not retried by the loop)
    assert len(factory.calls) == 4
    engine.dispose()
