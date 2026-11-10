"""create_batch and batch queries (task 16.2)."""
from __future__ import annotations

import io

import pytest
from fastapi import HTTPException
from hypothesis import given
from hypothesis import strategies as st
from sqlalchemy import func, select

from app.models.audit import AuditRecord
from app.models.import_batch import ImportBatch
from app.models.page import Page
from app.services import import_service
from app.services.image_store import LocalImageStore
from app.services.import_service import (
    batch_counts,
    batch_status,
    create_batch,
    get_import,
)
from tests.helpers import png_bytes


@pytest.fixture
def store(tmp_path):
    return LocalImageStore(tmp_path / "images")


def _files(*blobs: bytes) -> list[io.BytesIO]:
    return [io.BytesIO(b) for b in blobs]


def _stored(store: LocalImageStore) -> list[str]:
    root = store._root
    return sorted(p.name for p in root.glob("*")) if root.exists() else []


def _code(exc: HTTPException) -> str:
    return exc.detail["error_code"]


def test_creates_queued_pages_numbered_from_one(db, store):
    result = create_batch(db, store, _files(png_bytes(seed=1), png_bytes(seed=2)), 2023)
    assert [p.page_number for p in result.pages] == [1, 2]
    assert all(p.status == "queued" and p.year == 2023 for p in result.pages)
    assert all(p.import_batch_id == result.batch.id for p in result.pages)
    assert result.rejected_files == []
    assert len(_stored(store)) == 2
    actions = [a.action_type for a in db.scalars(select(AuditRecord)).all()]
    assert actions.count("import.create") == 1
    assert actions.count("page.upload") == 2


def test_rejected_files_keep_position_and_numbering_counts_stored_only(db, store):
    good1, good2 = png_bytes(seed=1), png_bytes(seed=2)
    result = create_batch(
        db, store, _files(good1, b"", b"not an image", good1, good2), None
    )
    assert [p.page_number for p in result.pages] == [1, 2]
    assert [(r["position"]) for r in result.rejected_files] == [2, 3, 4]
    assert result.rejected_files[0]["error_code"] == "IMAGE_EMPTY"
    assert result.rejected_files[2]["error_code"] == "PAGE_ALREADY_UPLOADED"
    assert result.rejected_files[2]["page_id"] == result.pages[0].id
    assert result.batch.rejected_files == result.rejected_files
    assert len(_stored(store)) == 2


def test_duplicate_of_existing_page_is_rejected(db, store):
    first = create_batch(db, store, _files(png_bytes(seed=1)), None)
    second = create_batch(db, store, _files(png_bytes(seed=1), png_bytes(seed=2)), None)
    assert [r["position"] for r in second.rejected_files] == [1]
    assert second.rejected_files[0]["page_id"] == first.pages[0].id
    assert [p.page_number for p in second.pages] == [1]


def test_zero_files(db, store):
    with pytest.raises(HTTPException) as exc:
        create_batch(db, store, [], None)
    assert exc.value.status_code == 422 and _code(exc.value) == "MISSING_REQUIRED_FIELD"


def test_thirty_ok_thirty_one_too_many(db, store):
    with pytest.raises(HTTPException) as exc:
        create_batch(db, store, _files(*[png_bytes(8, 8, s) for s in range(31)]), None)
    assert exc.value.status_code == 422 and _code(exc.value) == "TOO_MANY_PAGES"
    assert db.scalar(select(func.count()).select_from(ImportBatch)) == 0
    assert _stored(store) == []
    result = create_batch(db, store, _files(*[png_bytes(8, 8, s) for s in range(30)]), None)
    assert len(result.pages) == 30


def test_total_size_limit_deletes_stored_files(db, store, monkeypatch):
    blobs = [png_bytes(seed=s) for s in range(3)]
    monkeypatch.setattr(import_service, "MAX_IMPORT_BYTES", len(blobs[0]) * 2 + 1)
    with pytest.raises(HTTPException) as exc:
        create_batch(db, store, _files(*blobs), None)
    assert exc.value.status_code == 413 and _code(exc.value) == "IMPORT_TOO_LARGE"
    assert _stored(store) == []
    assert db.scalar(select(func.count()).select_from(ImportBatch)) == 0
    assert db.scalar(select(func.count()).select_from(Page)) == 0
    assert db.scalar(select(func.count()).select_from(AuditRecord)) == 0


def test_no_valid_pages_lists_rejected_files(db, store):
    with pytest.raises(HTTPException) as exc:
        create_batch(db, store, _files(b"", b"junk"), None)
    assert exc.value.status_code == 422 and _code(exc.value) == "NO_VALID_PAGES"
    assert [r["position"] for r in exc.value.detail["rejected_files"]] == [1, 2]
    assert db.scalar(select(func.count()).select_from(ImportBatch)) == 0
    assert _stored(store) == []


def test_get_import_and_not_found(db, store):
    created = create_batch(db, store, _files(png_bytes(seed=1), png_bytes(seed=2)), 2020)
    read = get_import(db, created.batch.id)
    assert read.status == "processing"
    assert read.counts["queued"] == 2 and sum(read.counts.values()) == 2
    assert [p.page_number for p in read.pages] == [1, 2]
    with pytest.raises(HTTPException) as exc:
        get_import(db, "missing")
    assert exc.value.status_code == 404 and _code(exc.value) == "IMPORT_NOT_FOUND"


def test_batch_counts_follow_page_statuses(db, store):
    created = create_batch(db, store, _files(png_bytes(seed=1), png_bytes(seed=2)), None)
    created.pages[0].status = "reviewed"
    created.pages[1].status = "pending_read"
    db.commit()
    counts = batch_counts(db, created.batch.id)
    assert counts["reviewed"] == 1 and counts["pending_read"] == 1
    assert get_import(db, created.batch.id).status == "completed_with_errors"


_count = st.integers(min_value=0, max_value=5)


@given(q=_count, r=_count, p=_count, d=_count)
def test_batch_status_rule(q, r, p, d):
    counts = {"queued": q, "reading": r, "pending_read": p, "ready_for_review": d}
    expected = (
        "processing" if q or r else "completed_with_errors" if p else "completed"
    )
    assert batch_status(counts) == expected
