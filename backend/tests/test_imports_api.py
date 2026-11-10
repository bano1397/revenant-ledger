"""Integration tests for old-register imports (page-review, task 16.7)."""
from __future__ import annotations

import json

from ghost_reader import ReadError

from app import dependencies as deps
from app.main import app
from app.models.audit import AuditRecord
from app.models.entry import Entry
from app.models.import_batch import ImportBatch
from app.models.page import Page
from app.models.page_row import PageRow
from tests.helpers import PRIMARY_TEST_MODEL, png_bytes, raw_page, raw_row

FALLBACK = "fallback-test-model"


def _script(app_client, *outcomes, model=PRIMARY_TEST_MODEL):
    app_client.factory._remaining.setdefault(model, []).extend(outcomes)


def _good(n: int = 1):
    return [raw_page([raw_row(customer=f"Cust{i}")]) for i in range(n)]


def _files(*blobs: bytes):
    return [("files", (f"p{i}.png", blob, "image/png")) for i, blob in enumerate(blobs)]


def _upload(app_client, *blobs: bytes, **form):
    return app_client.post("/imports", files=_files(*blobs), data=form)


def _stored_files(app_client):
    root = app_client.store._root
    return list(root.iterdir()) if root.exists() else []


def _blobs(n: int, start: int = 1):
    return [png_bytes(8, 8, seed) for seed in range(start, start + n)]


def _use_manual_runner(app_client, manual_runner):
    app.dependency_overrides[deps.get_import_runner] = lambda: manual_runner


def test_upload_several_files_reads_pages_in_order_and_completes(app_client):
    _script(app_client, *_good(3))
    resp = _upload(app_client, *_blobs(3), year="2024")
    assert resp.status_code == 202, resp.text
    queued = resp.json()
    assert queued["status"] == "processing"
    assert queued["counts"]["queued"] == 3
    assert [p["status"] for p in queued["pages"]] == ["queued"] * 3
    assert queued["rejected_files"] == []
    assert queued["year"] == 2024

    done = app_client.get(f"/imports/{queued['import_id']}").json()
    assert done["status"] == "completed"
    assert done["counts"]["ready_for_review"] == 3
    assert [p["page_number"] for p in done["pages"]] == [1, 2, 3]
    assert [p["status"] for p in done["pages"]] == ["ready_for_review"] * 3
    assert app_client.runner.kicks == 1
    # Each page is readable and carries its own row, read in upload order.
    names = []
    for p in done["pages"]:
        page = app_client.get(f"/pages/{p['page_id']}").json()
        assert page["status"] == "ready_for_review"
        rows = app_client.get(f"/pages/{p['page_id']}/rows").json()
        names.append(rows["items"][0]["fields"]["customer"]["current"])
    assert names == ["Cust0", "Cust1", "Cust2"]


def test_import_creates_no_entry_and_confirms_no_row(app_client):
    _script(app_client, *_good(2))
    assert _upload(app_client, *_blobs(2)).status_code == 202
    assert app_client.db.query(Entry).count() == 0
    rows = app_client.db.query(PageRow).all()
    assert len(rows) == 2
    assert all(r.status == "proposed" for r in rows)
    assert all(r.entry_id is None for r in rows)


def test_import_create_is_audited(app_client):
    _script(app_client, *_good(2))
    body = _upload(app_client, *_blobs(2), year="2023").json()
    records = (
        app_client.db.query(AuditRecord)
        .filter(AuditRecord.action_type == "import.create")
        .all()
    )
    assert len(records) == 1
    record = records[0]
    assert record.record_id == body["import_id"]
    assert record.record_type == "import"
    assert record.actor == "shopkeeper"
    after = json.loads(record.snapshot_after)
    assert after["year"] == 2023
    assert after["submitted_count"] == 2
    assert after["page_ids"] == [p["page_id"] for p in body["pages"]]


def test_thirty_files_accepted_thirty_one_rejected(app_client):
    _script(app_client, *_good(30))
    ok = _upload(app_client, *_blobs(30))
    assert ok.status_code == 202, ok.text
    assert len(ok.json()["pages"]) == 30

    batches_before = app_client.db.query(ImportBatch).count()
    stored_before = len(_stored_files(app_client))
    too_many = _upload(app_client, *_blobs(31, start=100))
    assert too_many.status_code == 422
    assert too_many.json()["error_code"] == "TOO_MANY_PAGES"
    assert app_client.db.query(ImportBatch).count() == batches_before
    assert len(_stored_files(app_client)) == stored_before


def test_total_size_over_limit_stores_nothing(app_client, monkeypatch):
    blobs = _blobs(3)
    monkeypatch.setattr(
        "app.services.import_service.MAX_IMPORT_BYTES", len(blobs[0]) + len(blobs[1]) + 1
    )
    resp = _upload(app_client, *blobs)
    assert resp.status_code == 413
    assert resp.json()["error_code"] == "IMPORT_TOO_LARGE"
    assert _stored_files(app_client) == []
    assert app_client.db.query(ImportBatch).count() == 0
    assert app_client.db.query(Page).count() == 0
    assert app_client.factory.calls == []


def test_zero_files_is_missing_required_field(app_client):
    resp = app_client.post("/imports", data={"year": "2024"})
    assert resp.status_code == 422
    assert resp.json()["error_code"] == "MISSING_REQUIRED_FIELD"
    assert app_client.db.query(ImportBatch).count() == 0


def test_mixed_valid_invalid_and_duplicate_files(app_client):
    good1, good2 = png_bytes(8, 8, 1), png_bytes(8, 8, 2)
    _script(app_client, *_good(2))
    resp = _upload(app_client, good1, b"", b"not an image", good1, good2)
    assert resp.status_code == 202, resp.text
    body = resp.json()
    assert [p["page_number"] for p in body["pages"]] == [1, 2]
    rejected = body["rejected_files"]
    assert [r["position"] for r in rejected] == [2, 3, 4]
    assert [r["error_code"] for r in rejected] == [
        "IMAGE_EMPTY",
        "IMAGE_UNSUPPORTED_FORMAT",
        "PAGE_ALREADY_UPLOADED",
    ]
    assert rejected[2]["page_id"] == body["pages"][0]["page_id"]
    assert len(_stored_files(app_client)) == 2
    # Rejected files are kept in the stored batch too.
    again = app_client.get(f"/imports/{body['import_id']}").json()
    assert again["rejected_files"] == rejected


def test_no_valid_pages_lists_rejected_files(app_client):
    resp = _upload(app_client, b"", b"garbage")
    assert resp.status_code == 422
    body = resp.json()
    assert body["error_code"] == "NO_VALID_PAGES"
    assert [r["position"] for r in body["rejected_files"]] == [1, 2]
    assert [r["error_code"] for r in body["rejected_files"]] == [
        "IMAGE_EMPTY",
        "IMAGE_UNSUPPORTED_FORMAT",
    ]
    assert app_client.db.query(ImportBatch).count() == 0
    assert _stored_files(app_client) == []


def test_failed_page_keeps_others_and_resume_completes_batch(app_client):
    _script(app_client, raw_page([raw_row(customer="A")]), ReadError(kind="timeout"))
    _script(app_client, raw_page([raw_row(customer="C")]))
    body = _upload(app_client, *_blobs(3)).json()
    statuses = {
        p["page_number"]: p["status"]
        for p in app_client.get(f"/imports/{body['import_id']}").json()["pages"]
    }
    # Pages are read in order: page 1 ok, page 2 times out, page 3 ok.
    assert statuses == {1: "ready_for_review", 2: "pending_read", 3: "ready_for_review"}
    state = app_client.get(f"/imports/{body['import_id']}").json()
    assert state["status"] == "completed_with_errors"
    assert state["counts"]["pending_read"] == 1
    failed = next(p for p in state["pages"] if p["status"] == "pending_read")
    assert failed["last_error_code"] == "READER_TIMEOUT"

    _script(app_client, raw_page([raw_row(customer="B")]))
    resumed = app_client.post(f"/imports/{body['import_id']}/resume")
    assert resumed.status_code == 202, resumed.text
    final = app_client.get(f"/imports/{body['import_id']}").json()
    assert final["status"] == "completed"
    assert final["counts"]["ready_for_review"] == 3
    assert final["counts"]["pending_read"] == 0
    assert all(p["last_error_code"] is None for p in final["pages"])
    assert app_client.db.query(Entry).count() == 0


def test_resume_returns_200_when_nothing_to_requeue(app_client):
    _script(app_client, *_good(1))
    body = _upload(app_client, *_blobs(1)).json()
    resp = app_client.post(f"/imports/{body['import_id']}/resume")
    assert resp.status_code == 200
    assert resp.json()["status"] == "completed"
    assert app_client.runner.kicks == 1  # only the upload kicked


def test_resume_while_pages_are_queued_is_import_in_progress(app_client, manual_runner):
    _use_manual_runner(app_client, manual_runner)
    body = _upload(app_client, *_blobs(2)).json()
    assert body["status"] == "processing"
    assert manual_runner.kicks == 1
    resp = app_client.post(f"/imports/{body['import_id']}/resume")
    assert resp.status_code == 409
    assert resp.json()["error_code"] == "IMPORT_IN_PROGRESS"
    assert manual_runner.kicks == 1


def test_resume_while_page_is_reading_is_import_in_progress(app_client, manual_runner):
    _use_manual_runner(app_client, manual_runner)
    body = _upload(app_client, *_blobs(1)).json()
    page = app_client.db.get(Page, body["pages"][0]["page_id"])
    page.status = "reading"
    page.reading_started_at = app_client.clock.now
    app_client.db.commit()
    resp = app_client.post(f"/imports/{body['import_id']}/resume")
    assert resp.status_code == 409
    assert resp.json()["error_code"] == "IMPORT_IN_PROGRESS"


def test_unknown_import_is_not_found(app_client):
    for call in (
        lambda: app_client.get("/imports/nope"),
        lambda: app_client.post("/imports/nope/resume"),
    ):
        resp = call()
        assert resp.status_code == 404
        assert resp.json()["error_code"] == "IMPORT_NOT_FOUND"


def test_reading_a_queued_or_reading_import_page_is_in_progress(app_client, manual_runner):
    _use_manual_runner(app_client, manual_runner)
    body = _upload(app_client, *_blobs(2)).json()
    queued_id, reading_id = (p["page_id"] for p in body["pages"])
    page = app_client.db.get(Page, reading_id)
    page.status = "reading"
    page.reading_started_at = app_client.clock.now
    app_client.db.commit()
    for page_id in (queued_id, reading_id):
        resp = app_client.post(f"/pages/{page_id}/read")
        assert resp.status_code == 409, resp.text
        assert resp.json()["error_code"] == "PAGE_READ_IN_PROGRESS"
    assert app_client.factory.calls == []


def test_fallback_applies_to_import_pages_without_http_error(app_client):
    _script(app_client, *[ReadError(kind="busy")] * 3)
    _script(app_client, raw_page([raw_row(customer="Fb")]), model=FALLBACK)
    resp = _upload(app_client, *_blobs(1))
    assert resp.status_code == 202, resp.text
    done = app_client.get(f"/imports/{resp.json()['import_id']}").json()
    assert done["status"] == "completed"
    page = app_client.get(f"/pages/{done['pages'][0]['page_id']}").json()
    assert page["status"] == "ready_for_review"
    assert page["fallback_used"] is True
    assert page["model_used"] == FALLBACK
    assert app_client.sleeper.waits == [2.0, 6.0]


def test_busy_is_retried_for_import_pages(app_client):
    _script(app_client, ReadError(kind="busy"), raw_page([raw_row()]))
    resp = _upload(app_client, *_blobs(1))
    assert resp.status_code == 202
    done = app_client.get(f"/imports/{resp.json()['import_id']}").json()
    assert done["status"] == "completed"
    assert app_client.sleeper.waits == [2.0]
    assert app_client.factory.calls == [PRIMARY_TEST_MODEL, PRIMARY_TEST_MODEL]


def test_busy_and_failed_fallback_leaves_page_pending_read_without_error_response(
    app_client,
):
    _script(app_client, *[ReadError(kind="busy")] * 3)
    _script(app_client, ReadError(kind="busy"), model=FALLBACK)
    resp = _upload(app_client, *_blobs(1))
    assert resp.status_code == 202
    done = app_client.get(f"/imports/{resp.json()['import_id']}").json()
    assert done["status"] == "completed_with_errors"
    assert done["pages"][0]["status"] == "pending_read"
    assert done["pages"][0]["last_error_code"] == "READER_BUSY"
