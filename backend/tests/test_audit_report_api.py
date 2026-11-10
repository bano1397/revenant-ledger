"""Integration tests for the audit report endpoints (page-review, task 16.11)."""
from __future__ import annotations

from ghost_reader import ReadError

from app.models.entry import Entry
from app.models.page_row import PageRow
from tests.helpers import PRIMARY_TEST_MODEL, png_bytes, raw_page, raw_row

REPORT_KEYS = {
    "page_id", "page_number", "import_id", "revision", "generated_at",
    "reference_date", "model_used", "totals", "suspicious_gaps", "duplicate_lines",
}


def _script(app_client, *outcomes):
    app_client.factory._remaining.setdefault(PRIMARY_TEST_MODEL, []).extend(outcomes)


def _import(app_client, n):
    files = [("files", (f"p{i}.png", png_bytes(seed=i + 1), "image/png")) for i in range(n)]
    resp = app_client.post("/imports", files=files, data={"year": "2024"})
    assert resp.status_code == 202, resp.text
    return app_client.get(f"/imports/{resp.json()['import_id']}").json()


def _report(app_client, page_id):
    return app_client.get(f"/pages/{page_id}/audit-report")


def _row_snapshot(app_client):
    app_client.db.expire_all()
    return sorted(
        (r.id, r.status, r.amount_paisa_current, r.date_current, r.customer_current)
        for r in app_client.db.query(PageRow).all()
    )


def test_reports_generated_when_batch_finishes_with_expected_shape(app_client):
    _script(app_client, raw_page([raw_row(amount_text="100")], written_total="100"))
    batch = _import(app_client, 1)
    assert batch["status"] == "completed"
    page_id = batch["pages"][0]["page_id"]
    resp = _report(app_client, page_id)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert set(body) == REPORT_KEYS
    assert body["page_id"] == page_id and body["page_number"] == 1
    assert body["import_id"] == batch["import_id"]
    assert body["revision"] == 1
    assert body["generated_at"]
    assert body["reference_date"] == "2024-11-05"
    assert body["model_used"] == PRIMARY_TEST_MODEL
    assert body["totals"] == {
        "written_total_paisa": 10000,
        "computed_total_paisa": 10000,
        "difference_paisa": 0,
        "excluded_row_count": 0,
        "status": "match",
    }
    assert body["suspicious_gaps"] == [] and body["duplicate_lines"] == []


def test_single_upload_page_has_no_report(app_client):
    _script(app_client, raw_page([raw_row()]))
    page = app_client.post(
        "/pages", files={"file": ("p.png", png_bytes(seed=3), "image/png")}
    ).json()
    resp = _report(app_client, page["page_id"])
    assert resp.status_code == 409
    assert resp.json()["error_code"] == "REPORT_NOT_AVAILABLE"
    assert _report(app_client, "nope").status_code == 404


def test_pending_read_page_gets_not_read_report(app_client):
    _script(app_client, raw_page([raw_row()]), ReadError(kind="timeout"))
    batch = _import(app_client, 2)
    assert batch["status"] == "completed_with_errors"
    bad = next(p for p in batch["pages"] if p["status"] == "pending_read")
    body = _report(app_client, bad["page_id"]).json()
    assert body["model_used"] is None
    assert body["totals"]["status"] == "not_read"
    assert body["totals"]["computed_total_paisa"] is None
    assert body["suspicious_gaps"] == [] and body["duplicate_lines"] == []


def test_regeneration_increments_revision_and_reference_date_override(app_client):
    _script(app_client, raw_page([raw_row()]))
    batch = _import(app_client, 1)
    page_id, import_id = batch["pages"][0]["page_id"], batch["import_id"]
    before = _row_snapshot(app_client)

    resp = app_client.post(f"/imports/{import_id}/audit-reports")
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert data["import_id"] == import_id
    assert data["reference_date"] == "2024-11-05"
    assert [r["revision"] for r in data["reports"]] == [2]

    resp = app_client.post(
        f"/imports/{import_id}/audit-reports", params={"reference_date": "2025-03-01"}
    )
    assert resp.status_code == 200
    assert resp.json()["reference_date"] == "2025-03-01"
    stored = _report(app_client, page_id).json()
    assert stored["revision"] == 3 and stored["reference_date"] == "2025-03-01"
    assert _row_snapshot(app_client) == before


def test_invalid_reference_date_is_rejected_without_new_revision(app_client):
    _script(app_client, raw_page([raw_row()]))
    batch = _import(app_client, 1)
    for bad in ("2024-13-45", "05/11/2024", "2024-2-3", "abc"):
        resp = app_client.post(
            f"/imports/{batch['import_id']}/audit-reports", params={"reference_date": bad}
        )
        assert resp.status_code == 422, bad
        assert resp.json()["error_code"] == "INVALID_DATE_FORMAT", bad
    assert _report(app_client, batch["pages"][0]["page_id"]).json()["revision"] == 1
    missing = app_client.post("/imports/nope/audit-reports")
    assert missing.status_code == 404


def test_gaps_use_current_values_and_totals_use_ai_values(app_client):
    _script(
        app_client,
        raw_page(
            [
                raw_row(date="2024-01-01", customer="Ali", amount_text="100"),
                raw_row(date="2024-06-01", customer="Sara", amount_text="50"),
            ],
            written_total="150",
        ),
    )
    batch = _import(app_client, 1)
    page_id, import_id = batch["pages"][0]["page_id"], batch["import_id"]

    first = _report(app_client, page_id).json()
    assert first["reference_date"] == "2024-06-01"
    assert [(g["display_name"], g["gap_days"], g["outstanding_paisa"]) for g in first["suspicious_gaps"]] == [
        ("Ali", 152, 10000)
    ]
    assert first["suspicious_gaps"][0]["last_jama_date"] is None

    rows = app_client.get(f"/pages/{page_id}/rows").json()["items"]
    ali = next(r for r in rows if r["fields"]["customer"]["current"] == "Ali")
    edit = app_client.patch(
        f"/pages/{page_id}/rows/{ali['row_id']}", json={"amount_paisa": 5000}
    )
    assert edit.status_code == 200, edit.text

    regenerated = app_client.post(f"/imports/{import_id}/audit-reports").json()["reports"][0]
    assert regenerated["revision"] == 2
    assert regenerated["suspicious_gaps"][0]["outstanding_paisa"] == 5000  # Current_Value
    assert regenerated["totals"]["computed_total_paisa"] == 15000  # AI value
    assert regenerated["totals"]["status"] == "match"


def test_duplicates_across_pages_listed_but_no_row_changed(app_client):
    same = lambda: raw_row(date="2024-11-05", customer="Ali", amount_text="100")  # noqa: E731
    _script(app_client, raw_page([same()]), raw_page([same()]))
    batch = _import(app_client, 2)
    before = _row_snapshot(app_client)
    p1, p2 = (p["page_id"] for p in batch["pages"])

    for page_id in (p1, p2):
        dups = _report(app_client, page_id).json()["duplicate_lines"]
        assert len(dups) == 1
        group = dups[0]
        assert group["amount_paisa"] == 10000 and group["type"] == "udhaar"
        assert group["date"] == "2024-11-05"
        assert [(o["page_id"], o["page_number"], o["line_number"]) for o in group["occurrences"]] == [
            (p1, 1, 1),
            (p2, 2, 1),
        ]

    app_client.post(f"/imports/{batch['import_id']}/audit-reports")
    assert _row_snapshot(app_client) == before
    assert all(status == "proposed" for _, status, *_ in before)
    assert app_client.db.query(Entry).count() == 0
