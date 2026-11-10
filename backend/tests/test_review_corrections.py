"""Integration tests for the corrections log through the API (page-review, task 14.14).

Covers requirements 7.1, 7.4, 7.11, 7.15, 7.16, 7.17, 7.18, 7.19, 7.20, 7.23 and 10.29.
"""
import io
import json
import os
import stat

import pytest
from PIL import Image

from tests.helpers import PRIMARY_TEST_MODEL, png_bytes, raw_page, raw_row

_seed = [5000]


def _upload(app_client, rows, data=None):
    _seed[0] += 1
    app_client.factory._remaining.setdefault(PRIMARY_TEST_MODEL, []).append(raw_page(rows))
    data = data if data is not None else png_bytes(width=400, height=300, seed=_seed[0])
    files = {"file": ("p.png", data, "image/png")}
    resp = app_client.post("/pages", files=files, data={"year": "2024"})
    assert resp.status_code == 201, resp.text
    return resp.json()


def _base(page, index=0):
    return f"/pages/{page['page_id']}/rows/{page['rows'][index]['row_id']}"


def _files(app_client):
    root = app_client.settings.corrections_dir
    return sorted(root.iterdir()) if root.exists() else []


def _records(app_client):
    return [json.loads(p.read_text(encoding="utf-8")) for p in _files(app_client) if p.suffix == ".json"]


def _size(content: bytes) -> tuple[int, int]:
    with Image.open(io.BytesIO(content)) as img:
        return img.size


def _customer(app_client, name):
    resp = app_client.post("/customers", json={"name": name})
    assert resp.status_code == 201, resp.text
    return resp.json()["id"]


def test_edit_writes_json_and_png_with_crop_metadata(app_client):
    page = _upload(app_client, [raw_row(box_2d=[100, 100, 300, 500])])
    base = _base(page)
    resp = app_client.patch(base, json={"amount_paisa": 2500})
    assert resp.status_code == 200, resp.text
    assert resp.json()["notices"] == []

    files = _files(app_client)
    assert len(files) == 2
    (record,) = _records(app_client)
    stem = record["correction_id"]
    assert {p.name for p in files} == {f"{stem}.json", f"{stem}.png"}
    assert record["crop_file"] == f"{stem}.png"
    assert record["crop_url"] == f"{base}/crop"
    assert record["model_used"] == PRIMARY_TEST_MODEL
    assert record["field"] == "amount_paisa"
    assert record["ai_value"] == 10000 and record["corrected_value"] == 2500
    assert record["previous_value"] == 10000


def test_crop_copy_has_same_dimensions_as_crop_endpoint(app_client):
    page = _upload(app_client, [raw_row(box_2d=[100, 100, 300, 500])])
    base = _base(page)
    served = app_client.get(f"{base}/crop")
    assert served.status_code == 200
    assert app_client.patch(base, json={"item": "Rice"}).status_code == 200
    (record,) = _records(app_client)
    copy = (app_client.settings.corrections_dir / record["crop_file"]).read_bytes()
    assert _size(copy) == _size(served.content)
    assert _size(copy)[0] < 400  # a real crop, not the whole page


def test_full_page_fallback_follows_1600_pixel_rule(app_client):
    data = png_bytes(width=3200, height=2000, seed=777)
    page = _upload(app_client, [raw_row(box_2d=None)], data=data)
    base = _base(page)
    served = app_client.get(f"{base}/crop")
    assert _size(served.content) == (1600, 1000)
    assert app_client.patch(base, json={"item": "Rice"}).status_code == 200
    (record,) = _records(app_client)
    copy = (app_client.settings.corrections_dir / record["crop_file"]).read_bytes()
    assert _size(copy) == (1600, 1000)
    assert record["bbox"] == {"x_min": 0.0, "y_min": 0.0, "x_max": 1.0, "y_max": 1.0}


def test_deleting_page_image_leaves_crop_copy_untouched(app_client):
    page = _upload(app_client, [raw_row(box_2d=[100, 100, 300, 500])])
    assert app_client.patch(_base(page), json={"item": "Rice"}).status_code == 200
    (record,) = _records(app_client)
    png_path = app_client.settings.corrections_dir / record["crop_file"]
    before = png_path.read_bytes()
    for path in app_client.store._root.iterdir():
        path.unlink()
    assert png_path.read_bytes() == before
    assert Image.open(io.BytesIO(png_path.read_bytes())).format == "PNG"
    assert len(_records(app_client)) == 1


def test_missing_page_image_gives_200_with_notice_and_no_files(app_client):
    page = _upload(app_client, [raw_row()])
    for path in app_client.store._root.iterdir():
        path.unlink()
    resp = app_client.patch(_base(page), json={"item": "Rice"})
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["fields"]["item"]["current"] == "Rice"  # the edit itself is kept
    (notice,) = body["notices"]
    assert notice["code"] == "CORRECTION_LOG_FAILED"
    assert notice["message"].strip()
    assert any("\u0600" <= ch <= "\u06ff" for ch in notice["message_ur"])
    assert _files(app_client) == []  # no JSON, no PNG, no temp file


@pytest.mark.skipif(os.geteuid() == 0, reason="root ignores directory permissions")
def test_failing_logger_gives_same_notice(app_client):
    page = _upload(app_client, [raw_row()])
    root = app_client.settings.corrections_dir
    root.mkdir(parents=True, exist_ok=True)
    root.chmod(stat.S_IRUSR | stat.S_IXUSR)
    try:
        resp = app_client.patch(_base(page), json={"item": "Rice"})
    finally:
        root.chmod(stat.S_IRWXU)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["fields"]["item"]["current"] == "Rice"
    (notice,) = body["notices"]
    assert notice["code"] == "CORRECTION_LOG_FAILED"
    assert notice["message"].strip() and notice["message_ur"].strip()
    assert _files(app_client) == []


def test_link_and_create_customer_actions_write_no_correction(app_client):
    cid = _customer(app_client, "Zainab Bibi")
    page = _upload(app_client, [raw_row(customer="Zeenat B"), raw_row(customer="Kareem")])
    link = app_client.post(f"{_base(page, 0)}/customer", json={"action": "link", "customer_id": cid})
    assert link.status_code == 200, link.text
    create = app_client.post(f"{_base(page, 1)}/customer", json={"action": "create_new"})
    assert create.status_code == 201, create.text
    assert _files(app_client) == []


def test_filling_unclear_field_writes_null_ai_value(app_client):
    page = _upload(app_client, [raw_row(item=None, confidence="low")])
    row = page["rows"][0]
    assert row["fields"]["item"]["unclear"] is True and row["fields"]["item"]["ai"] is None
    resp = app_client.patch(_base(page), json={"item": "Tea"})
    assert resp.status_code == 200, resp.text
    (record,) = _records(app_client)
    assert record["field"] == "item"
    assert record["ai_value"] is None
    assert record["corrected_value"] == "Tea"
    assert record["previous_value"] is None
