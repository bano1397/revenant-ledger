"""Integration tests for page upload and read (page-review, task 12.8)."""
from ghost_reader import ReadError

from app.config import MAX_IMAGE_BYTES
from app.models.audit import AuditRecord  # noqa: F401  (ensures model is loaded)
from app.models.entry import Entry
from app.models.page import Page
from tests.helpers import PRIMARY_TEST_MODEL, png_bytes, raw_page, raw_row


def _script(app_client, *outcomes, model=PRIMARY_TEST_MODEL):
    app_client.factory._remaining.setdefault(model, []).extend(outcomes)


def _upload(app_client, data=None, filename="page.png", ctype="image/png", **form):
    payload = data if data is not None else png_bytes(seed=1)
    return app_client.post("/pages", files={"file": (filename, payload, ctype)}, data=form)


def _stored_files(app_client):
    root = app_client.store._root
    return list(root.iterdir()) if root.exists() else []


def _page_count(app_client):
    return app_client.db.query(Page).count()


def _assert_nothing_happened(app_client):
    assert _stored_files(app_client) == []
    assert _page_count(app_client) == 0
    assert app_client.factory.calls == []


def _padded_png(total: int) -> bytes:
    base = png_bytes(seed=11)
    return base + b"\x00" * (total - len(base))


def test_upload_success_rows_in_order_and_no_entries(app_client):
    _script(
        app_client,
        raw_page([raw_row(customer="Ali"), raw_row(customer="Sara", amount_text="50")]),
    )
    resp = _upload(app_client)
    assert resp.status_code == 201, resp.text
    body = resp.json()
    assert body["status"] == "ready_for_review"
    assert [r["line_number"] for r in body["rows"]] == [1, 2]
    assert [r["fields"]["customer"]["current"] for r in body["rows"]] == ["Ali", "Sara"]
    assert body["rows"][0]["fields"]["amount_paisa"]["current"] == 10000
    assert body["rows"][1]["status"] == "proposed"
    assert app_client.db.query(Entry).count() == 0
    assert len(_stored_files(app_client)) == 1
    assert app_client.get(f"/pages/{body['page_id']}").json()["status"] == "ready_for_review"


def test_zero_row_page_is_reviewed_with_warnings_and_no_entry(app_client):
    _script(app_client, raw_page([]))
    resp = _upload(app_client)
    assert resp.status_code == 201, resp.text
    body = resp.json()
    assert body["status"] == "reviewed"
    assert body["rows"] == []
    assert isinstance(body["warnings"], list)
    assert app_client.db.query(Entry).count() == 0


def test_year_and_page_number_are_passed_and_stored(app_client):
    _script(app_client, raw_page([raw_row()]))
    body = _upload(app_client, year="2024", page_number="7").json()
    assert body["year"] == 2024 and body["page_number"] == 7
    fetched = app_client.get(f"/pages/{body['page_id']}").json()
    assert fetched["year"] == 2024 and fetched["page_number"] == 7


def test_year_reaches_reader_and_completes_yearless_dates(app_client):
    _script(app_client, raw_page([raw_row(date="5 Nov")]), raw_page([raw_row(date="5 Nov")]))
    with_year = _upload(app_client, data=png_bytes(seed=51), year="2024").json()
    assert with_year["rows"][0]["fields"]["date"]["current"] == "2024-11-05"

    # Omitted year: the date stays unclear instead of being guessed.
    no_year = _upload(app_client, data=png_bytes(seed=52)).json()
    assert no_year["year"] is None and no_year["page_number"] is None
    date = no_year["rows"][0]["fields"]["date"]
    assert date["current"] is None and date["unclear"] is True
    assert "date" in no_year["rows"][0]["missing_fields"]


def test_invalid_year_values(app_client):
    for bad in ("abc", "1899", "2101", "20.5"):
        resp = _upload(app_client, year=bad)
        assert resp.status_code == 422, bad
        assert resp.json()["error_code"] == "INVALID_YEAR", bad
    _assert_nothing_happened(app_client)


def test_year_boundaries_accepted(app_client):
    _script(app_client, raw_page([]), raw_page([]))
    assert _upload(app_client, data=png_bytes(seed=21), year="1900").status_code == 201
    assert _upload(app_client, data=png_bytes(seed=22), year="2100").status_code == 201


def test_invalid_page_number_values(app_client):
    for bad in ("0", "-1", "x", "1.5"):
        resp = _upload(app_client, page_number=bad)
        assert resp.status_code == 422, bad
        assert resp.json()["error_code"] == "INVALID_PAGE_NUMBER", bad
    _assert_nothing_happened(app_client)


def test_missing_file_part(app_client):
    resp = app_client.post("/pages", data={"year": "2024"})
    assert resp.status_code == 422
    assert resp.json()["error_code"] == "MISSING_REQUIRED_FIELD"
    _assert_nothing_happened(app_client)


def test_empty_image(app_client):
    resp = _upload(app_client, data=b"")
    assert resp.status_code == 422
    assert resp.json()["error_code"] == "IMAGE_EMPTY"
    _assert_nothing_happened(app_client)


def test_image_size_limit_boundaries(app_client):
    assert MAX_IMAGE_BYTES == 10_485_760
    too_big = _upload(app_client, data=_padded_png(MAX_IMAGE_BYTES + 1))
    assert too_big.status_code == 413
    assert too_big.json()["error_code"] == "IMAGE_TOO_LARGE"
    _assert_nothing_happened(app_client)

    _script(app_client, raw_page([raw_row()]))
    ok = _upload(app_client, data=_padded_png(MAX_IMAGE_BYTES))
    assert ok.status_code == 201, ok.text


def test_unsupported_format(app_client):
    resp = _upload(app_client, data=b"GIF89a" + b"\x00" * 64, filename="a.gif", ctype="image/gif")
    assert resp.status_code == 422
    assert resp.json()["error_code"] == "IMAGE_UNSUPPORTED_FORMAT"
    _assert_nothing_happened(app_client)


def test_undecodable_image(app_client):
    truncated = png_bytes(width=200, height=200, seed=5)[:40]
    resp = _upload(app_client, data=truncated)
    assert resp.status_code == 422
    assert resp.json()["error_code"] == "IMAGE_UNDECODABLE"
    _assert_nothing_happened(app_client)


def test_duplicate_upload_conflicts_unless_allowed(app_client):
    data = png_bytes(seed=31)
    _script(app_client, raw_page([raw_row()]), raw_page([raw_row()]))
    first = _upload(app_client, data=data).json()

    dup = _upload(app_client, data=data)
    assert dup.status_code == 409
    assert dup.json()["error_code"] == "PAGE_ALREADY_UPLOADED"
    assert dup.json()["page_id"] == first["page_id"]
    assert _page_count(app_client) == 1

    allowed = _upload(app_client, data=data, allow_duplicate="true")
    assert allowed.status_code == 201, allowed.text
    assert allowed.json()["page_id"] != first["page_id"]
    assert _page_count(app_client) == 2


def test_unclear_fields_are_kept_null_with_missing_fields(app_client):
    _script(
        app_client,
        raw_page(
            [
                raw_row(amount_text=None, confidence="low"),
                raw_row(date=None, confidence="low"),
                raw_row(type=None, confidence="low"),
            ]
        ),
    )
    resp = _upload(app_client)
    assert resp.status_code == 201, resp.text
    rows = resp.json()["rows"]
    assert len(rows) == 3
    for row, field in zip(rows, ("amount_paisa", "date", "type")):
        state = row["fields"][field]
        assert state["current"] is None
        assert state["unclear"] is True
        assert state["confidence"] == "low"
        assert field in row["missing_fields"]
        assert row["complete"] is False
        assert row["status"] == "proposed"
    assert app_client.db.query(Entry).count() == 0


def test_unknown_page_is_404(app_client):
    resp = app_client.get("/pages/does-not-exist")
    assert resp.status_code == 404
    assert resp.json()["error_code"] == "PAGE_NOT_FOUND"


def test_reader_failure_keeps_page_recoverable(app_client):
    _script(app_client, ReadError(kind="busy"), ReadError(kind="busy"), ReadError(kind="busy"))
    _script(app_client, ReadError(kind="busy"), model="fallback-test-model")
    resp = _upload(app_client, data=png_bytes(seed=41))
    assert resp.status_code == 503
    assert _page_count(app_client) == 1
    assert len(_stored_files(app_client)) == 1
