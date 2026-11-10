"""Integration tests for rows, edits, matches and customer actions (page-review, task 14.4)."""
from app.models.audit import AuditRecord
from tests.helpers import PRIMARY_TEST_MODEL, png_bytes, raw_page, raw_row

_seed = [100]


def _upload(app_client, rows, year="2024"):
    _seed[0] += 1
    app_client.factory._remaining.setdefault(PRIMARY_TEST_MODEL, []).append(raw_page(rows))
    files = {"file": ("p.png", png_bytes(seed=_seed[0]), "image/png")}
    resp = app_client.post("/pages", files=files, data={"year": year})
    assert resp.status_code == 201, resp.text
    return resp.json()


def _base(page, index=0):
    return f"/pages/{page['page_id']}/rows/{page['rows'][index]['row_id']}"


def _customer(app_client, name):
    resp = app_client.post("/customers", json={"name": name})
    assert resp.status_code == 201, resp.text
    return resp.json()["id"]


def _audit_count(app_client, action, record_id=None):
    app_client.db.expire_all()
    q = app_client.db.query(AuditRecord).filter(AuditRecord.action_type == action)
    if record_id:
        q = q.filter(AuditRecord.record_id == record_id)
    return q.count()


def _correction_files(app_client):
    root = app_client.settings.corrections_dir
    return sorted(root.iterdir()) if root.exists() else []


# ---------------------------------------------------------------- list and get
def test_row_shape_and_ordering(app_client):
    page = _upload(
        app_client,
        [raw_row(customer="Ali"), raw_row(customer="Sara", item=None, confidence="low")],
    )
    pid = page["page_id"]
    items = app_client.get(f"/pages/{pid}/rows").json()["items"]
    assert [r["line_number"] for r in items] == [1, 2]
    row = items[0]
    assert {
        "row_id", "line_number", "status", "fields", "bbox", "crop_url", "warnings",
        "missing_fields", "complete", "eligible_for_confirm_all", "customer_link",
        "match", "entry_id", "entry_status", "duplicate_of_entry_ids",
    } <= set(row)
    assert row["crop_url"] == f"/pages/{pid}/rows/{row['row_id']}/crop"
    amount = row["fields"]["amount_paisa"]
    assert amount["current"] == 10000 and amount["ai"] == 10000
    assert amount["confidence"] == "high" and amount["unclear"] is False
    assert amount["edited"] is False
    assert set(row["fields"]) == {"date", "customer", "item", "amount_paisa", "type"}
    # Customer is not linked yet (no existing customer), so it is missing.
    assert row["customer_link"]["link_status"] == "unresolved"
    assert row["customer_link"]["customer_id"] is None
    assert row["missing_fields"] == ["customer"]
    assert row["complete"] is False and row["eligible_for_confirm_all"] is False
    assert row["entry_id"] is None and row["entry_status"] is None
    assert row["duplicate_of_entry_ids"] == []
    got = app_client.get(f"/pages/{pid}/rows/{row['row_id']}").json()
    assert got == row

    low = items[1]["fields"]["item"]
    assert low["current"] is None and low["unclear"] is True and low["confidence"] == "low"


def test_exact_match_autolinks_and_row_is_eligible(app_client):
    cid = _customer(app_client, "Ali")
    page = _upload(app_client, [raw_row(customer="ali")])
    row = page["rows"][0]
    assert row["customer_link"] == {
        "customer_id": cid, "customer_name": "Ali", "link_status": "auto_exact",
    }
    assert row["missing_fields"] == []
    assert row["complete"] is True and row["eligible_for_confirm_all"] is True
    assert row["match"]["status"] == "exact"
    assert _audit_count(app_client, "page_row.link_customer", row["row_id"]) == 1


def test_rows_list_status_filter_and_pagination(app_client):
    page = _upload(app_client, [raw_row(), raw_row(customer="Sara"), raw_row(customer="Bilal")])
    pid = page["page_id"]
    app_client.post(f"{_base(page, 1)}/reject")
    rejected = app_client.get(f"/pages/{pid}/rows", params={"status": "rejected"}).json()
    assert rejected["total"] == 1 and rejected["items"][0]["line_number"] == 2
    paged = app_client.get(f"/pages/{pid}/rows", params={"limit": 2, "offset": 2}).json()
    assert paged["total"] == 3 and [r["line_number"] for r in paged["items"]] == [3]


# ------------------------------------------------------------------------ PATCH
def test_patch_success_sets_high_confidence_and_audits(app_client):
    page = _upload(app_client, [raw_row(date=None, amount_text="100", confidence="medium")])
    base = _base(page)
    rid = page["rows"][0]["row_id"]
    resp = app_client.patch(
        base, json={"date": "2024-12-01", "amount_paisa": 2500, "type": "jama", "item": "Rice"}
    )
    assert resp.status_code == 200, resp.text
    fields = resp.json()["fields"]
    assert fields["date"]["current"] == "2024-12-01" and fields["date"]["unclear"] is False
    assert fields["date"]["confidence"] == "high" and fields["date"]["edited"] is True
    assert fields["date"]["ai"] is None
    assert fields["amount_paisa"]["current"] == 2500
    assert fields["amount_paisa"]["ai"] == 10000
    assert fields["amount_paisa"]["confidence"] == "high"
    assert fields["type"]["current"] == "jama" and fields["item"]["current"] == "Rice"
    assert fields["customer"]["edited"] is False
    assert _audit_count(app_client, "page_row.update", rid) == 4  # one per changed field
    assert len(_correction_files(app_client)) >= 2  # json + png per edited AI-read field


def test_patch_same_value_is_noop(app_client):
    page = _upload(app_client, [raw_row()])
    base, rid = _base(page), page["rows"][0]["row_id"]
    resp = app_client.patch(base, json={"amount_paisa": 10000, "customer": "Ali", "type": "udhaar"})
    assert resp.status_code == 200, resp.text
    assert resp.json()["fields"]["amount_paisa"]["edited"] is False
    assert _audit_count(app_client, "page_row.update", rid) == 0
    assert _correction_files(app_client) == []


def test_patch_validation_errors_change_nothing(app_client):
    page = _upload(app_client, [raw_row()])
    base = _base(page)
    before = app_client.get(base).json()

    cases = [
        ({"amount_paisa": 100.5}, "FLOAT_MONEY_VALUE"),
        ({"amount_paisa": 0}, None),
        ({"amount_paisa": 1_000_000_000_000}, None),
        ({"amount_paisa": "12"}, None),
        ({"date": "2024-02-30"}, "INVALID_DATE_FORMAT"),
        ({"date": "not a date"}, "INVALID_DATE_FORMAT"),
        ({"type": "gift"}, "INVALID_ENTRY_TYPE"),
        ({"customer": "   "}, "VALIDATION_ERROR"),
        ({"customer": "a" * 201}, "VALIDATION_ERROR"),
        ({"item": "x" * 501}, "VALIDATION_ERROR"),
        ({"date": None}, None),
        ({"customer": None}, None),
        ({"type": None}, None),
        ({"unknown": 1}, None),
    ]
    for body, code in cases:
        resp = app_client.patch(base, json=body)
        assert resp.status_code == 422, (body, resp.text)
        if code:
            assert resp.json()["error_code"] == code, (body, resp.text)
    # A valid field next to an invalid one: nothing is applied.
    mixed = app_client.patch(base, json={"item": "Tea", "type": "gift"})
    assert mixed.status_code == 422
    assert app_client.get(base).json() == before


def test_patch_accepts_urdu_numeral_date(app_client):
    page = _upload(app_client, [raw_row()])
    resp = app_client.patch(_base(page), json={"date": "۰۵ نومبر ۲۰۲۴"})
    assert resp.status_code == 200, resp.text
    assert resp.json()["fields"]["date"]["current"] == "2024-11-05"


def test_patch_empty_body_and_not_found(app_client):
    page = _upload(app_client, [raw_row()])
    base = _base(page)
    assert app_client.patch(base, json={}).json()["error_code"] == "NO_FIELDS_TO_UPDATE"
    assert app_client.patch(base, json={}).status_code == 422
    missing_row = app_client.patch(f"/pages/{page['page_id']}/rows/nope", json={"item": "x"})
    assert missing_row.status_code == 404 and missing_row.json()["error_code"] == "ROW_NOT_FOUND"
    missing_page = app_client.patch(f"/pages/nope/rows/{page['rows'][0]['row_id']}", json={"item": "x"})
    assert missing_page.status_code == 404
    assert missing_page.json()["error_code"] == "PAGE_NOT_FOUND"


def test_patch_state_conflicts(app_client):
    cid = _customer(app_client, "Ali")
    page = _upload(app_client, [raw_row(customer="Ali"), raw_row(customer="Sara")])
    confirmed_base, rejected_base = _base(page, 0), _base(page, 1)
    assert app_client.post(f"{confirmed_base}/confirm").status_code == 200
    assert app_client.post(f"{rejected_base}/reject").status_code == 200

    resp = app_client.patch(confirmed_base, json={"item": "Tea"})
    assert resp.status_code == 409 and resp.json()["error_code"] == "ROW_ALREADY_CONFIRMED"
    resp = app_client.patch(rejected_base, json={"item": "Tea"})
    assert resp.status_code == 409 and resp.json()["error_code"] == "ROW_ALREADY_REJECTED"
    resp = app_client.post(f"{confirmed_base}/restore")
    assert resp.status_code == 409 and resp.json()["error_code"] == "ROW_NOT_REJECTED"
    assert cid


def test_customer_edit_clears_link_and_rematches(app_client):
    ali = _customer(app_client, "Ali")
    sara = _customer(app_client, "Sara")
    page = _upload(app_client, [raw_row(customer="Ali")])
    base, rid = _base(page), page["rows"][0]["row_id"]
    assert page["rows"][0]["customer_link"]["customer_id"] == ali

    relinked = app_client.patch(base, json={"customer": "Sara"}).json()
    assert relinked["customer_link"]["customer_id"] == sara
    assert relinked["customer_link"]["link_status"] == "auto_exact"
    assert _audit_count(app_client, "page_row.link_customer", rid) == 2

    cleared = app_client.patch(base, json={"customer": "Totally New Person"}).json()
    assert cleared["customer_link"] == {
        "customer_id": None, "customer_name": None, "link_status": "unresolved",
    }
    assert cleared["match"]["status"] == "none"
    assert cleared["match"]["suggestion"]["proposed_name"] == "Totally New Person"
    assert "customer" in cleared["missing_fields"]


# --------------------------------------------------------------------- matches
def test_matches_none_with_suggestion_and_unclear_name(app_client):
    page = _upload(app_client, [raw_row(customer="  Newcomer  "), raw_row(customer=None)])
    first = app_client.get(f"{_base(page, 0)}/customer-matches").json()
    assert first["status"] == "none" and first["candidates"] == []
    assert first["suggestion"] == {"suggestion": "new_customer", "proposed_name": "Newcomer"}
    unclear = app_client.get(f"{_base(page, 1)}/customer-matches").json()
    assert unclear["status"] == "none" and unclear["candidates"] == []
    assert unclear.get("suggestion") is None
    assert page["rows"][1]["fields"]["customer"]["unclear"] is True


def test_matches_exact_probable_and_ambiguous(app_client):
    zaid = _customer(app_client, "Zainab Bibi")
    exact = app_client.get("/customer-matches", params={"name": "zainab  bibi"}).json()
    assert exact["status"] == "exact"
    assert exact["candidates"][0]["customer_id"] == zaid and exact["candidates"][0]["score"] == 100
    assert exact["candidates"][0]["matched_via"] == "name"
    assert exact.get("suggestion") is None

    probable = app_client.get("/customer-matches", params={"name": "Zainab Bibii"}).json()
    assert probable["status"] == "probable"
    assert probable["candidates"][0]["customer_id"] == zaid
    assert 80 <= probable["candidates"][0]["score"] < 100

    _customer(app_client, "Ahmed")
    _customer(app_client, "Ahmad")
    ambiguous = app_client.get("/customer-matches", params={"name": "Ahmed"}).json()
    assert ambiguous["status"] == "ambiguous" and len(ambiguous["candidates"]) == 2

    # Row-level endpoint reflects the same result and never auto-links.
    page = _upload(app_client, [raw_row(customer="Ahmed")])
    row = page["rows"][0]
    assert row["customer_link"]["link_status"] == "unresolved"
    assert app_client.get(f"{_base(page)}/customer-matches").json()["status"] == "ambiguous"
    prob_page = _upload(app_client, [raw_row(customer="Zainab Bibii")])
    assert prob_page["rows"][0]["customer_link"]["link_status"] == "unresolved"
    assert app_client.get(f"{_base(prob_page)}/customer-matches").json()["status"] == "probable"


def test_matches_via_alias(app_client):
    cid = _customer(app_client, "Ali Khan")
    assert app_client.post(f"/customers/{cid}/aliases", json={"alias": "علی"}).status_code == 201
    found = app_client.get("/customer-matches", params={"name": "علی"}).json()
    assert found["status"] == "exact"
    assert found["candidates"][0]["matched_via"] == "alias"


def test_row_matches_not_found(app_client):
    page = _upload(app_client, [raw_row()])
    bad_row = app_client.get(f"/pages/{page['page_id']}/rows/nope/customer-matches")
    assert bad_row.status_code == 404 and bad_row.json()["error_code"] == "ROW_NOT_FOUND"
    bad_page = app_client.get("/pages/nope/rows/x/customer-matches")
    assert bad_page.json()["error_code"] == "PAGE_NOT_FOUND"


# ------------------------------------------------------------ customer actions
def test_link_without_and_with_alias(app_client):
    cid = _customer(app_client, "Zainab Bibi")
    page = _upload(app_client, [raw_row(customer="Zeenat B"), raw_row(customer="Zeenat B")])

    plain = app_client.post(f"{_base(page, 0)}/customer", json={"action": "link", "customer_id": cid})
    assert plain.status_code == 200, plain.text
    body = plain.json()
    assert body["customer_id"] == cid and body["customer_created"] is False
    assert body["alias_saved"] is False
    assert body["row"]["customer_link"]["link_status"] == "shopkeeper"
    assert body["row"]["customer_link"]["customer_id"] == cid
    assert app_client.get(f"/customers/{cid}/aliases").json() == []

    aliased = app_client.post(
        f"{_base(page, 1)}/customer",
        json={"action": "link", "customer_id": cid, "save_alias": True},
    )
    assert aliased.status_code == 200, aliased.text
    assert aliased.json()["alias_saved"] is True
    aliases = [a["alias"] for a in app_client.get(f"/customers/{cid}/aliases").json()]
    assert aliases == ["Zeenat B"]
    assert _audit_count(app_client, "page_row.link_customer", page["rows"][1]["row_id"]) == 1


def test_save_alias_skipped_when_name_key_equals_customer_name(app_client):
    cid = _customer(app_client, "Zainab Bibi")
    page = _upload(app_client, [raw_row(customer="ZAINAB bibi.")])
    resp = app_client.post(
        f"{_base(page)}/customer", json={"action": "link", "customer_id": cid, "save_alias": True}
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["alias_saved"] is False
    assert app_client.get(f"/customers/{cid}/aliases").json() == []


def test_create_new_default_name_explicit_name_and_alias(app_client):
    page = _upload(app_client, [raw_row(customer="Kareem"), raw_row(customer="Kareem Bhai")])

    default = app_client.post(f"{_base(page, 0)}/customer", json={"action": "create_new"})
    assert default.status_code == 201, default.text
    body = default.json()
    assert body["customer_created"] is True and body["alias_saved"] is False
    assert body["row"]["customer_link"]["customer_name"] == "Kareem"
    assert body["row"]["customer_link"]["link_status"] == "shopkeeper"
    assert app_client.get(f"/customers/{body['customer_id']}").json()["name"] == "Kareem"

    named = app_client.post(
        f"{_base(page, 1)}/customer",
        json={"action": "create_new", "name": "Abdul Kareem", "save_alias": True},
    )
    assert named.status_code == 201, named.text
    assert named.json()["row"]["customer_link"]["customer_name"] == "Abdul Kareem"
    assert named.json()["alias_saved"] is True
    cid = named.json()["customer_id"]
    assert [a["alias"] for a in app_client.get(f"/customers/{cid}/aliases").json()] == ["Kareem Bhai"]


def test_customer_action_errors(app_client):
    page = _upload(app_client, [raw_row(customer="Kareem")])
    base = f"{_base(page)}/customer"

    missing = app_client.post(base, json={"action": "link", "customer_id": "nope"})
    assert missing.status_code == 404 and missing.json()["error_code"] == "CUSTOMER_NOT_FOUND"

    gone = _customer(app_client, "Gone")
    assert app_client.delete(f"/customers/{gone}").status_code == 204
    deleted = app_client.post(base, json={"action": "link", "customer_id": gone})
    assert deleted.status_code == 404 and deleted.json()["error_code"] == "CUSTOMER_NOT_FOUND"

    bad_action = app_client.post(base, json={"action": "nope"})
    assert bad_action.status_code == 422
    assert bad_action.json()["error_code"] == "VALIDATION_ERROR"
    blank = app_client.post(base, json={"action": "create_new", "name": "   "})
    assert blank.status_code == 422
    # Nothing was created or linked by the failed requests.
    assert app_client.get(f"{_base(page)}").json()["customer_link"]["customer_id"] is None
    assert "Kareem" not in [c["name"] for c in app_client.get("/customers").json()]


def test_customer_actions_on_non_proposed_rows(app_client):
    cid = _customer(app_client, "Ali")
    page = _upload(app_client, [raw_row(customer="Ali"), raw_row(customer="Sara")])
    confirmed, rejected = _base(page, 0), _base(page, 1)
    assert app_client.post(f"{confirmed}/confirm").status_code == 200
    assert app_client.post(f"{rejected}/reject").status_code == 200

    for body in ({"action": "link", "customer_id": cid}, {"action": "create_new"}):
        c = app_client.post(f"{confirmed}/customer", json=body)
        assert c.status_code == 409 and c.json()["error_code"] == "ROW_ALREADY_CONFIRMED"
        r = app_client.post(f"{rejected}/customer", json=body)
        assert r.status_code == 409 and r.json()["error_code"] == "ROW_ALREADY_REJECTED"
    # create_new on a non-proposed row must not leave a customer behind.
    assert [c["name"] for c in app_client.get("/customers").json()] == ["Ali"]


def test_confirmed_row_reports_entry_and_duplicate_ids(app_client):
    _customer(app_client, "Ali")
    first = _upload(app_client, [raw_row(customer="Ali")])
    resp = app_client.post(f"{_base(first)}/confirm")
    assert resp.status_code == 200, resp.text
    entry_id = resp.json()["entry_id"]
    assert resp.json()["entry_status"] == "confirmed" and resp.json()["status"] == "confirmed"

    second = _upload(app_client, [raw_row(customer="Ali")])
    row = second["rows"][0]
    assert row["duplicate_of_entry_ids"] == [entry_id]
    assert row["entry_id"] is None
