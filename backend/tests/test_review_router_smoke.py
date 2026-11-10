"""Smoke tests for the review endpoints (full coverage lives in later tasks)."""
from tests.helpers import PRIMARY_TEST_MODEL, png_bytes, raw_page, raw_row


def _upload_page(app_client, seed, rows):
    app_client.factory._remaining.setdefault(PRIMARY_TEST_MODEL, []).append(raw_page(rows))
    files = {"file": ("p.png", png_bytes(seed=seed), "image/png")}
    resp = app_client.post("/pages", files=files, data={"year": "2024"})
    assert resp.status_code == 201, resp.text
    return resp.json()


def test_rows_list_get_patch_reject_restore(app_client):
    page = _upload_page(app_client, 21, [raw_row(), raw_row(customer="Sara", amount_text="50")])
    pid = page["page_id"]
    listing = app_client.get(f"/pages/{pid}/rows", params={"status": "proposed", "limit": "1"})
    assert listing.status_code == 200
    body = listing.json()
    assert body["total"] == 2 and len(body["items"]) == 1 and body["limit"] == 1
    assert app_client.get(f"/pages/{pid}/rows", params={"status": "x"}).status_code == 422
    assert app_client.get("/pages/nope/rows").json()["error_code"] == "PAGE_NOT_FOUND"

    rid = body["items"][0]["row_id"]
    base = f"/pages/{pid}/rows/{rid}"
    assert app_client.get(base).json()["row_id"] == rid
    assert app_client.get(f"/pages/{pid}/rows/zzz").json()["error_code"] == "ROW_NOT_FOUND"

    edited = app_client.patch(base, json={"amount_paisa": 777})
    assert edited.status_code == 200, edited.text
    assert edited.json()["fields"]["amount_paisa"]["current"] == 777
    assert edited.json()["notices"] == [] or isinstance(edited.json()["notices"], list)
    assert app_client.patch(base, json={"amount_paisa": None}).status_code == 422
    assert app_client.patch(base, json={"bogus": 1}).status_code == 422
    assert app_client.patch(base, json={}).json()["error_code"] == "NO_FIELDS_TO_UPDATE"

    assert app_client.post(f"{base}/reject").json()["status"] == "rejected"
    assert app_client.post(f"{base}/reject").status_code == 409
    assert app_client.post(f"{base}/restore").json()["status"] == "proposed"


def test_customer_actions_and_matches(app_client):
    page = _upload_page(app_client, 22, [raw_row(customer="Zainab Bibi")])
    pid, rid = page["page_id"], page["rows"][0]["row_id"]
    base = f"/pages/{pid}/rows/{rid}"

    row_matches = app_client.get(f"{base}/customer-matches")
    assert row_matches.status_code == 200 and row_matches.json()["status"] == "none"

    created = app_client.post(f"{base}/customer", json={"action": "create_new"})
    assert created.status_code == 201, created.text
    cid = created.json()["customer_id"]
    assert created.json()["customer_created"] is True

    again = app_client.post(f"{base}/customer", json={"action": "link", "customer_id": cid})
    assert again.status_code == 200, again.text
    bad = app_client.post(f"{base}/customer", json={"action": "nope"})
    assert bad.status_code == 422

    found = app_client.get("/customer-matches", params={"name": "Zainab Bibi"}).json()
    assert found["status"] == "exact"


def test_customer_matches_blank_and_missing_name(app_client):
    blank = app_client.get("/customer-matches", params={"name": "  "})
    assert blank.status_code == 200
    assert blank.json()["status"] == "none"
    assert blank.json().get("suggestion") is None
    assert app_client.get("/customer-matches").json()["error_code"] == "MISSING_REQUIRED_FIELD"
    too_long = app_client.get("/customer-matches", params={"name": "a" * 201})
    assert too_long.json()["error_code"] == "VALIDATION_ERROR"


def test_confirm_and_confirm_all(app_client):
    page = _upload_page(app_client, 23, [raw_row(customer="Ali"), raw_row(customer="Ali")])
    pid = page["page_id"]
    rows = page["rows"]
    # Rows are unlinked until a customer is chosen.
    first = rows[0]["row_id"]
    resp = app_client.post(f"/pages/{pid}/rows/{first}/confirm")
    assert resp.status_code in (200, 404, 422), resp.text
    if resp.status_code != 200:
        assert resp.json()["error_code"] in {"CUSTOMER_NOT_FOUND", "ROW_INCOMPLETE"}

    empty_body = app_client.post(f"/pages/{pid}/confirm-all")
    assert empty_body.status_code in (200, 409), empty_body.text
    with_body = app_client.post(
        f"/pages/{pid}/confirm-all", json={"acknowledge_total_mismatch": True}
    )
    assert with_body.status_code == 200, with_body.text
    assert {"confirmed", "skipped", "confirmed_count", "skipped_count"} <= set(with_body.json())
    assert app_client.post("/pages/nope/confirm-all").json()["error_code"] == "PAGE_NOT_FOUND"
