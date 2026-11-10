"""Smoke tests for the pages router (upload, read, list, get, image, crop)."""
from ghost_reader import ReadError

from app.main import app
from tests.helpers import PRIMARY_TEST_MODEL, png_bytes, raw_page, raw_row


def _script(app_client, *outcomes, model=PRIMARY_TEST_MODEL):
    app_client.factory._remaining.setdefault(model, []).extend(outcomes)


def _upload(app_client, data=None, **form):
    files = {"file": ("page.png", data if data is not None else png_bytes(seed=1), "image/png")}
    return app_client.post("/pages", files=files, data=form)


def test_upload_reads_and_returns_page_with_rows(app_client):
    _script(app_client, raw_page([raw_row(), raw_row(customer="Sara", amount_text="50")]))
    resp = _upload(app_client, year="2024", page_number="3")
    assert resp.status_code == 201, resp.text
    body = resp.json()
    assert body["status"] == "ready_for_review"
    assert body["year"] == 2024 and body["page_number"] == 3
    assert len(body["rows"]) == 2
    assert body["rows"][0]["fields"]["amount_paisa"]["current"] == 10000


def test_empty_form_fields_count_as_absent_and_zero_rows_return_warnings(app_client):
    _script(app_client, raw_page([]))
    resp = _upload(app_client, year="", page_number="")
    assert resp.status_code == 201, resp.text
    body = resp.json()
    assert body["year"] is None and body["page_number"] is None
    assert body["rows"] == []
    assert "warnings" in body


def test_invalid_year_and_missing_file(app_client):
    assert _upload(app_client, year="abc").json()["error_code"] == "INVALID_YEAR"
    resp = app_client.post("/pages", data={"year": "2024"})
    assert resp.status_code == 422
    assert resp.json()["error_code"] == "MISSING_REQUIRED_FIELD"


def test_oversize_without_content_length_is_rejected(app_client, monkeypatch):
    from app.routers import pages as pages_router

    monkeypatch.setattr(pages_router, "MAX_IMAGE_BYTES", 100)
    resp = _upload(app_client, data=png_bytes(width=200, height=200, seed=2))
    assert resp.status_code == 413
    assert resp.json()["error_code"] == "IMAGE_TOO_LARGE"


def test_duplicate_upload_is_409(app_client):
    _script(app_client, raw_page([raw_row()]))
    data = png_bytes(seed=3)
    first = _upload(app_client, data=data).json()
    resp = _upload(app_client, data=data)
    assert resp.status_code == 409
    body = resp.json()
    assert body["error_code"] == "PAGE_ALREADY_UPLOADED"
    assert body["page_id"] == first["page_id"]


def test_reader_failure_keeps_page_and_sets_retry_after(app_client):
    _script(app_client, *[ReadError(kind="busy") for _ in range(3)])
    # Fixture settings carry a fallback model; script it to fail too.
    _script(app_client, ReadError(kind="busy"), model="fallback-test-model")
    resp = _upload(app_client, data=png_bytes(seed=4))
    assert resp.status_code == 503
    body = resp.json()
    assert body["error_code"] == "READER_BUSY"
    assert body["retry_after_seconds"] == 60
    assert resp.headers["Retry-After"] == "60"
    page = app_client.get(f"/pages/{body['page_id']}").json()
    assert page["status"] == "pending_read"
    assert page["last_error_code"] == "READER_BUSY"

    # A later explicit read succeeds.
    _script(app_client, raw_page([raw_row()]))
    again = app_client.post(f"/pages/{body['page_id']}/read")
    assert again.status_code == 200, again.text
    assert again.json()["status"] == "ready_for_review"
    assert app_client.post(f"/pages/{body['page_id']}/read").status_code == 409


def test_list_get_image_and_crop(app_client):
    data = png_bytes(seed=5)
    _script(app_client, raw_page([raw_row()]))
    created = _upload(app_client, data=data).json()
    pid, rid = created["page_id"], created["rows"][0]["row_id"]

    listing = app_client.get("/pages", params={"status": "ready_for_review"}).json()
    assert listing["total"] == 1 and listing["items"][0]["page_id"] == pid
    assert app_client.get("/pages", params={"status": "nope"}).status_code == 422
    assert app_client.get("/pages", params={"limit": "0"}).json()["error_code"] == "INVALID_PAGINATION"
    assert app_client.get(f"/pages/{pid}").json()["page_id"] == pid
    assert app_client.get("/pages/missing").json()["error_code"] == "PAGE_NOT_FOUND"

    image = app_client.get(f"/pages/{pid}/image")
    assert image.status_code == 200 and image.content == data
    assert image.headers["Cache-Control"] == "private, no-store"

    crop = app_client.get(f"/pages/{pid}/rows/{rid}/crop")
    assert crop.status_code == 200
    assert crop.headers["content-type"] == "image/png"
    assert crop.headers["Cache-Control"] == "private, no-store"
    assert app_client.get(f"/pages/{pid}/rows/nope/crop").json()["error_code"] == "ROW_NOT_FOUND"


def test_missing_image_file_gives_404(app_client):
    _script(app_client, raw_page([raw_row()]))
    pid = _upload(app_client, data=png_bytes(seed=6)).json()["page_id"]
    for path in app_client.store._root.iterdir():
        path.unlink()
    resp = app_client.get(f"/pages/{pid}/image")
    assert resp.status_code == 404
    assert resp.json()["error_code"] == "PAGE_IMAGE_MISSING"


def test_no_static_mount_for_image_dir():
    from starlette.staticfiles import StaticFiles

    assert not any(isinstance(getattr(r, "app", None), StaticFiles) for r in app.routes)
