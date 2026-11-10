"""Property 18: import pages are independent and batch status follows page statuses.

For any batch of 1 to 30 files and any per-page reader outcomes, every Page ends
read or ``pending_read`` (with ``last_error_code`` and its photo kept) regardless
of the others, pages are read in ``page_number`` order, the batch status follows
the page statuses, counts sum to the page count, no Entry is created and no row
is confirmed. ``resume`` with a succeeding reader reads every ``pending_read``
Page. Invalid files are listed in ``rejected_files`` at exactly their positions.

**Validates: Requirements 5.6, 5.7, 5.8, 5.9, 5.10, 5.12, 5.13, 5.14, 8.19**
"""
from __future__ import annotations

import io
import shutil
import uuid
from pathlib import Path

import pytest
from fastapi import HTTPException
from hypothesis import HealthCheck, given, settings, strategies as st
from sqlalchemy import func, select

from app.models.entry import Entry
from app.models.page import Page
from app.models.page_row import PageRow
from app.services import import_service
from app.services.image_store import LocalImageStore
from app.services.import_service import ManualImportRunner, create_batch, drain, resume
from app.services.reader_gateway import ReaderGateway
from ghost_reader import ReadError
from tests.helpers import (
    PRIMARY_TEST_MODEL,
    FakeReaderFactory,
    RecordingSleeper,
    make_env,
    make_settings,
    png_bytes,
    raw_page,
    raw_row,
)

OUTCOMES = ("rows", "empty", "fail")  # ready_for_review, reviewed, pending_read
EXPECTED_STATUS = {"rows": "ready_for_review", "empty": "reviewed", "fail": "pending_read"}


@pytest.fixture(scope="module")
def work_dir(tmp_path_factory) -> Path:
    return tmp_path_factory.mktemp("import_independence")


def _outcome(kind: str):
    if kind == "rows":
        return raw_page([raw_row()])
    if kind == "empty":
        return raw_page([])
    return ReadError(kind="timeout")


def _pages(db, batch_id):
    db.expire_all()
    return list(
        db.scalars(
            select(Page).where(Page.import_batch_id == batch_id).order_by(Page.page_number)
        )
    )


def _expected_batch_status(statuses: list[str]) -> str:
    if any(s in ("queued", "reading") for s in statuses):
        return "processing"
    return "completed_with_errors" if "pending_read" in statuses else "completed"


@settings(
    max_examples=15,
    deadline=None,
    suppress_health_check=[HealthCheck.too_slow, HealthCheck.data_too_large],
)
@given(outcomes=st.lists(st.sampled_from(OUTCOMES), min_size=1, max_size=30))
def test_pages_are_independent_and_batch_status_follows(work_dir, outcomes):
    base = work_dir / uuid.uuid4().hex
    try:
        with make_env() as env:
            db = env.session
            cfg = make_settings(base)
            store = LocalImageStore(base / "images")
            files = [io.BytesIO(png_bytes(seed=i + 1)) for i in range(len(outcomes))]
            created = create_batch(db, store, files, 2024)
            batch_id = created.batch.id
            n = len(outcomes)

            # Before any read: all queued, batch is processing
            assert [p.page_number for p in _pages(db, batch_id)] == list(range(1, n + 1))
            assert import_service.get_import(db, batch_id).status == "processing"

            factory = FakeReaderFactory({PRIMARY_TEST_MODEL: [_outcome(k) for k in outcomes]})
            gateway = ReaderGateway(factory, RecordingSleeper(), cfg)
            assert drain(env.session_factory, store, gateway) == n

            # Pages were read one at a time in page_number order: the i-th scripted
            # outcome landed on page i, and the reader was called exactly n times.
            assert len(factory.calls) == n
            pages = _pages(db, batch_id)
            for page, kind in zip(pages, outcomes):
                assert page.status == EXPECTED_STATUS[kind]
                assert store.exists(page.image_key)  # photo kept in every case
                if kind == "fail":
                    assert page.last_error_code
                else:
                    assert page.last_error_code is None

            statuses = [p.status for p in pages]
            read = import_service.get_import(db, batch_id)
            assert read.status == _expected_batch_status(statuses)
            assert sum(read.counts.values()) == n
            assert read.counts["pending_read"] == outcomes.count("fail")
            assert read.counts["ready_for_review"] == outcomes.count("rows")
            assert read.counts["reviewed"] == outcomes.count("empty")

            # Nothing saved silently
            assert db.scalar(select(func.count()).select_from(Entry)) == 0
            assert not db.scalars(
                select(PageRow).where(PageRow.status == "confirmed")
            ).all()

            # Resume with a succeeding reader reads every pending_read page
            failed = outcomes.count("fail")
            if failed:
                factory._remaining[PRIMARY_TEST_MODEL] = [raw_page([raw_row()]) for _ in range(failed)]
                runner = ManualImportRunner()
                out = resume(db, batch_id, None, runner)
                assert out.status_code == 202 and out.requeued == failed
                assert drain(env.session_factory, store, gateway) == failed
            else:
                out = resume(db, batch_id, None, ManualImportRunner())
                assert out.status_code == 200 and out.requeued == 0
            pages = _pages(db, batch_id)
            assert all(p.status in ("ready_for_review", "reviewed") for p in pages)
            assert import_service.get_import(db, batch_id).status == "completed"
            assert db.scalar(select(func.count()).select_from(Entry)) == 0
    finally:
        shutil.rmtree(base, ignore_errors=True)


@settings(
    max_examples=15,
    deadline=None,
    suppress_health_check=[HealthCheck.too_slow, HealthCheck.data_too_large],
)
@given(valid=st.lists(st.booleans(), min_size=1, max_size=30).filter(any))
def test_rejected_files_list_exactly_the_invalid_positions(work_dir, valid):
    base = work_dir / uuid.uuid4().hex
    try:
        with make_env() as env:
            db = env.session
            store = LocalImageStore(base / "images")
            files = [
                io.BytesIO(png_bytes(seed=i + 1) if ok else b"definitely not an image")
                for i, ok in enumerate(valid)
            ]
            created = create_batch(db, store, files, None)

            invalid_positions = [i for i, ok in enumerate(valid, start=1) if not ok]
            assert [r["position"] for r in created.rejected_files] == invalid_positions
            read = import_service.get_import(db, created.batch.id)
            assert [r.position for r in read.rejected_files] == invalid_positions

            # Only valid files are stored, numbered from 1 without gaps
            n_valid = sum(valid)
            pages = _pages(db, created.batch.id)
            assert [p.page_number for p in pages] == list(range(1, n_valid + 1))
            assert all(store.exists(p.image_key) for p in pages)
            assert db.scalar(select(func.count()).select_from(Page)) == n_valid
    finally:
        shutil.rmtree(base, ignore_errors=True)


def test_all_invalid_files_raise_no_valid_pages_with_every_position(tmp_path):
    with make_env() as env:
        store = LocalImageStore(tmp_path / "images")
        with pytest.raises(HTTPException) as err:
            create_batch(env.session, store, [io.BytesIO(b"x"), io.BytesIO(b"y")], None)
        assert err.value.status_code == 422
        assert err.value.detail["error_code"] == "NO_VALID_PAGES"
        assert [r["position"] for r in err.value.detail["rejected_files"]] == [1, 2]
