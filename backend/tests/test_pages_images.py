"""Integration tests for GET /pages/{id}, /pages, /image and /crop.

Covers page-review requirements 1.24, 1.25, 2.2, 2.5, 2.6, 2.8, 2.11, 2.12,
2.13 and 3.3.
"""
import io

from PIL import Image
from starlette.routing import Mount

from app.main import app
from tests.helpers import PRIMARY_TEST_MODEL, jpeg_bytes, png_bytes, raw_page, raw_row


def _script(app_client, *outcomes, model=PRIMARY_TEST_MODEL):
    app_client.factory._remaining.setdefault(model, []).extend(outcomes)


def _upload(app_client, rows, data=None, **form):
    _script(app_client, raw_page(rows))
    files = {"file": ("page.png", data if data is not None else png_bytes(seed=1), "image/png")}
    resp = app_client.post("/pages", files=files, data=form)
    assert resp.status_code == 201, resp.text
    return resp.json()


def _size(content: bytes) -> tuple[int, int]:
    with Image.open(io.BytesIO(content)) as img:
        return img.size


def test_get_page_fields_and_row_counts(app_client):
    created = _upload(
        app_client,
        [raw_row(), raw_row(customer="Sara"), raw_row(customer="Bilal")],
        year="2024",
        page_number="7",
    )
    resp = app_client.get(f"/pages/{created['page_id']}")
    assert resp.status_code == 200
    body = resp.json()
    assert body["page_id"] == created["page_id"]
    assert body["status"] == "ready_for_review"
    assert body["page_number"] == 7 and body["year"] == 2024
    assert body["import_batch_id"] is None
    assert body["model_used"] == PRIMARY_TEST_MODEL
    assert body["fallback_used"] is False
    assert body["models_tried"] == [PRIMARY_TEST_MODEL]
    assert body["last_error_code"] is None
    assert body["read_attempts"] >= 1
    assert isinstance(body["warnings"], list)
    assert body["row_counts"] == {"proposed": 3, "confirmed": 0, "rejected": 0}
    for key in ("schema_name", "arithmetic"):
        assert key in body


def test_get_page_unknown_id_is_404(app_client):
    resp = app_client.get("/pages/does-not-exist")
    assert resp.status_code == 404
    assert resp.json()["error_code"] == "PAGE_NOT_FOUND"


def test_list_newest_first_and_status_filter(app_client):
    first = _upload(app_client, [raw_row()], data=png_bytes(seed=11))
    second = _upload(app_client, [], data=png_bytes(seed=12))  # zero rows -> reviewed
    third = _upload(app_client, [raw_row()], data=png_bytes(seed=13))

    everything = app_client.get("/pages").json()
    assert everything["total"] == 3
    ids = [p["page_id"] for p in everything["items"]]
    assert set(ids) == {first["page_id"], second["page_id"], third["page_id"]}
    created = [p["created_at"] for p in everything["items"]]
    assert created == sorted(created, reverse=True)

    ready = app_client.get("/pages", params={"status": "ready_for_review"}).json()
    assert ready["total"] == 2
    assert {p["page_id"] for p in ready["items"]} == {first["page_id"], third["page_id"]}
    reviewed = app_client.get("/pages", params={"status": "reviewed"}).json()
    assert [p["page_id"] for p in reviewed["items"]] == [second["page_id"]]

    paged = app_client.get("/pages", params={"limit": 1, "offset": 1}).json()
    assert paged["total"] == 3 and len(paged["items"]) == 1
    assert paged["limit"] == 1 and paged["offset"] == 1


def test_image_bytes_and_headers(app_client):
    data = png_bytes(seed=21)
    created = _upload(app_client, [raw_row()], data=data)
    resp = app_client.get(f"/pages/{created['page_id']}/image")
    assert resp.status_code == 200
    assert resp.content == data
    assert resp.headers["content-type"] == "image/png"
    assert resp.headers["Cache-Control"] == "private, no-store"


def test_image_unknown_page_is_404(app_client):
    resp = app_client.get("/pages/nope/image")
    assert resp.status_code == 404
    assert resp.json()["error_code"] == "PAGE_NOT_FOUND"


def test_crop_png_headers_and_boxed_crop_is_smaller_than_page(app_client):
    data = png_bytes(width=400, height=300, seed=22)
    created = _upload(
        app_client, [raw_row(box_2d=[100, 100, 300, 500])], data=data
    )
    pid, rid = created["page_id"], created["rows"][0]["row_id"]
    resp = app_client.get(f"/pages/{pid}/rows/{rid}/crop")
    assert resp.status_code == 200
    assert resp.headers["content-type"] == "image/png"
    assert resp.headers["Cache-Control"] == "private, no-store"
    assert resp.content.startswith(b"\x89PNG\r\n\x1a\n")
    width, height = _size(resp.content)
    assert width < 400 and height < 300


def test_full_page_fallback_returns_whole_page(app_client):
    data = png_bytes(width=400, height=300, seed=23)
    created = _upload(app_client, [raw_row(box_2d=None)], data=data)
    row = created["rows"][0]
    assert (row["bbox"]["x_min"], row["bbox"]["y_min"]) == (0.0, 0.0)
    assert (row["bbox"]["x_max"], row["bbox"]["y_max"]) == (1.0, 1.0)
    resp = app_client.get(f"/pages/{created['page_id']}/rows/{row['row_id']}/crop")
    assert resp.status_code == 200
    assert _size(resp.content) == (400, 300)


def test_crop_404s(app_client):
    one = _upload(app_client, [raw_row()], data=png_bytes(seed=31))
    two = _upload(app_client, [raw_row()], data=png_bytes(seed=32))
    row_one = one["rows"][0]["row_id"]

    missing_page = app_client.get(f"/pages/nope/rows/{row_one}/crop")
    assert missing_page.status_code == 404
    assert missing_page.json()["error_code"] == "PAGE_NOT_FOUND"

    missing_row = app_client.get(f"/pages/{one['page_id']}/rows/nope/crop")
    assert missing_row.status_code == 404
    assert missing_row.json()["error_code"] == "ROW_NOT_FOUND"

    wrong_page = app_client.get(f"/pages/{two['page_id']}/rows/{row_one}/crop")
    assert wrong_page.status_code == 404
    assert wrong_page.json()["error_code"] == "ROW_NOT_FOUND"


def test_deleted_image_file_gives_page_image_missing_not_500(app_client):
    created = _upload(app_client, [raw_row()], data=png_bytes(seed=41))
    pid, rid = created["page_id"], created["rows"][0]["row_id"]
    for path in app_client.store._root.iterdir():
        path.unlink()

    for url in (f"/pages/{pid}/image", f"/pages/{pid}/rows/{rid}/crop"):
        resp = app_client.get(url)
        assert resp.status_code == 404
        assert resp.json()["error_code"] == "PAGE_IMAGE_MISSING"

    # The page record itself is still readable.
    assert app_client.get(f"/pages/{pid}").status_code == 200


def test_stored_image_is_exif_upright(app_client):
    # 64x48 JPEG tagged orientation 6 (rotate 90 CW) is 48x64 once upright.
    data = jpeg_bytes(width=64, height=48, orientation=6, seed=51)
    created = _upload(app_client, [raw_row()], data=data)
    resp = app_client.get(f"/pages/{created['page_id']}/image")
    assert resp.status_code == 200
    assert _size(resp.content) == (48, 64)
    with Image.open(io.BytesIO(resp.content)) as img:
        assert img.getexif().get(0x0112, 1) == 1


def test_no_static_mount_serves_image_dir(app_client):
    _upload(app_client, [raw_row()], data=png_bytes(seed=61))
    assert not any(isinstance(r, Mount) for r in app.routes)
    stored = next(app_client.store._root.iterdir()).name
    for url in (f"/{stored}", f"/page_images/{stored}", f"/static/{stored}", f"/images/{stored}"):
        assert app_client.get(url).status_code == 404
