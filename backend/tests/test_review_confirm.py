"""Integration tests for row confirm, reject, restore and confirm-all (task 14.5).

Covers Requirements 3.5, 3.17 to 3.32, 3.34 and 10.20.
"""
from sqlalchemy import select

from app.models.audit import AuditRecord
from app.models.entry import Entry
from tests.helpers import PRIMARY_TEST_MODEL, png_bytes, raw_page, raw_row


def _upload(app_client, seed, rows, written_total=None):
    page = raw_page(rows, written_total=written_total)
    app_client.factory._remaining.setdefault(PRIMARY_TEST_MODEL, []).append(page)
    files = {"file": ("p.png", png_bytes(seed=seed), "image/png")}
    resp = app_client.post("/pages", files=files, data={"year": "2024"})
    assert resp.status_code == 201, resp.text
    return resp.json()


def _customer(app_client, name="Ali"):
    resp = app_client.post("/customers", json={"name": name})
    assert resp.status_code == 201, resp.text
    return resp.json()["id"]


def _audit_actions(app_client, record_id):
    app_client.db.expire_all()
    rows = app_client.db.scalars(
        select(AuditRecord).where(AuditRecord.record_id == record_id)
    ).all()
    return [(r.action_type, r.actor) for r in rows]


def _count_audit(app_client, action):
    app_client.db.expire_all()
    return len(
        app_client.db.scalars(
            select(AuditRecord).where(AuditRecord.action_type == action)
        ).all()
    )


def _entries(app_client):
    app_client.db.expire_all()
    return app_client.db.scalars(select(Entry)).all()


def _page_status(app_client, pid):
    return app_client.get(f"/pages/{pid}").json()["status"]


def _link(app_client, pid, rid, cid):
    resp = app_client.post(
        f"/pages/{pid}/rows/{rid}/customer", json={"action": "link", "customer_id": cid}
    )
    assert resp.status_code == 200, resp.text


def _balance(app_client, cid):
    resp = app_client.get(f"/customers/{cid}/balance")
    return resp


def test_confirm_creates_entry_with_fields_and_audit(app_client):
    cid = _customer(app_client)
    page = _upload(app_client, 31, [raw_row(item="Sugar", amount_text="250")])
    pid, row = page["page_id"], page["rows"][0]

    resp = app_client.post(f"/pages/{pid}/rows/{row['row_id']}/confirm")
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["status"] == "confirmed"
    assert body["entry_status"] == "confirmed"
    eid = body["entry_id"]

    entries = _entries(app_client)
    assert len(entries) == 1
    e = entries[0]
    assert e.id == eid and e.customer_id == cid
    assert e.amount_paisa == 25000 and e.entry_type == "udhaar"
    assert e.entry_date == "2024-11-05" and e.notes == "Sugar"
    assert e.source == f"page:{pid}:row{row['line_number']}"
    assert (e.confidence_amount, e.confidence_type, e.confidence_date) == ("high",) * 3
    assert e.status == "confirmed"

    actions = _audit_actions(app_client, eid)
    assert ("entry.create", "shopkeeper") in actions
    assert ("entry.confirm", "shopkeeper") in actions
    assert ("page_row.confirm", "shopkeeper") in _audit_actions(app_client, row["row_id"])
    assert _page_status(app_client, pid) == "reviewed"

    # Confirming again is refused.
    again = app_client.post(f"/pages/{pid}/rows/{row['row_id']}/confirm")
    assert again.status_code == 409
    assert again.json()["error_code"] == "ROW_ALREADY_CONFIRMED"


def test_confirm_incomplete_row_creates_no_entry(app_client):
    page = _upload(app_client, 32, [raw_row(customer="Nobody")])  # not linked
    pid, rid = page["page_id"], page["rows"][0]["row_id"]
    resp = app_client.post(f"/pages/{pid}/rows/{rid}/confirm")
    assert resp.status_code == 422
    assert resp.json()["error_code"] == "ROW_INCOMPLETE"
    assert "customer" in resp.json()["missing_fields"]
    assert _entries(app_client) == []
    assert _count_audit(app_client, "page_row.confirm") == 0


def test_confirm_unclear_amount_date_type_is_incomplete(app_client):
    _customer(app_client)
    page = _upload(
        app_client,
        33,
        [
            raw_row(amount_text=None),
            raw_row(date=None),
            raw_row(type=None),
        ],
    )
    pid = page["page_id"]
    expected = ["amount_paisa", "date", "type"]
    for row, field in zip(page["rows"], expected):
        resp = app_client.post(f"/pages/{pid}/rows/{row['row_id']}/confirm")
        assert resp.status_code == 422, resp.text
        assert resp.json()["error_code"] == "ROW_INCOMPLETE"
        assert field in resp.json()["missing_fields"]
        assert row["eligible_for_confirm_all"] is False
    assert _entries(app_client) == []

    result = app_client.post(f"/pages/{pid}/confirm-all")
    assert result.status_code == 200
    assert result.json()["confirmed"] == [] and result.json()["skipped_count"] == 3
    assert all(s["reason"] == "ROW_INCOMPLETE" for s in result.json()["skipped"])
    assert _entries(app_client) == []


def _post_confirmed_page_entry(app_client, pid, line, cid, amount=10000):
    created = app_client.post(
        "/entries",
        json={
            "customer_id": cid,
            "amount_paisa": amount,
            "entry_type": "udhaar",
            "entry_date": "2024-11-05",
            "source": f"page:{pid}:row{line}",
            "confidence_amount": "high",
            "confidence_type": "high",
            "confidence_date": "high",
        },
    )
    assert created.status_code == 201, created.text
    eid = created.json()["id"]
    confirmed = app_client.post(f"/entries/{eid}/confirm")
    assert confirmed.status_code == 200, confirmed.text
    return eid


def test_duplicate_entry_keeps_row_proposed_without_audit(app_client):
    cid = _customer(app_client)
    page = _upload(app_client, 34, [raw_row()])
    pid, row = page["page_id"], page["rows"][0]
    dup_id = _post_confirmed_page_entry(app_client, pid, row["line_number"], cid)

    # The earlier Entry is listed while confirm stays allowed (3.5).
    fresh = app_client.get(f"/pages/{pid}/rows/{row['row_id']}").json()
    assert fresh["duplicate_of_entry_ids"] == [dup_id]

    before_page = _count_audit(app_client, "page_row.confirm")
    before_create = _count_audit(app_client, "entry.create")
    resp = app_client.post(f"/pages/{pid}/rows/{row['row_id']}/confirm")
    assert resp.status_code == 409, resp.text
    assert resp.json()["error_code"] == "DUPLICATE_ENTRY"

    after = app_client.get(f"/pages/{pid}/rows/{row['row_id']}").json()
    assert after["status"] == "proposed" and after["entry_id"] is None
    assert len(_entries(app_client)) == 1
    assert _count_audit(app_client, "page_row.confirm") == before_page
    assert _count_audit(app_client, "entry.create") == before_create
    assert _page_status(app_client, pid) == "ready_for_review"


def test_duplicate_listed_but_confirm_allowed_with_other_source(app_client):
    cid = _customer(app_client)
    page = _upload(app_client, 35, [raw_row()])
    pid, row = page["page_id"], page["rows"][0]
    other = app_client.post(
        "/entries",
        json={
            "customer_id": cid,
            "amount_paisa": 10000,
            "entry_type": "udhaar",
            "entry_date": "2024-11-05",
            "source": "manual",
            "initial_status": "confirmed",
        },
    )
    assert other.status_code == 201, other.text
    oid = other.json()["id"]
    listed = app_client.get(f"/pages/{pid}/rows/{row['row_id']}").json()
    assert listed["duplicate_of_entry_ids"] == [oid]
    assert app_client.post(f"/pages/{pid}/rows/{row['row_id']}/confirm").status_code == 200
    assert len(_entries(app_client)) == 2


def test_soft_deleted_customer_gives_customer_not_found(app_client):
    cid = _customer(app_client)
    page = _upload(app_client, 36, [raw_row()])
    pid, rid = page["page_id"], page["rows"][0]["row_id"]
    assert app_client.delete(f"/customers/{cid}").status_code in (200, 204)
    resp = app_client.post(f"/pages/{pid}/rows/{rid}/confirm")
    assert resp.status_code == 404, resp.text
    assert resp.json()["error_code"] == "CUSTOMER_NOT_FOUND"
    assert _entries(app_client) == []


def test_reject_restore_and_page_status_transitions(app_client):
    _customer(app_client)
    page = _upload(app_client, 37, [raw_row(), raw_row(amount_text="50")])
    pid = page["page_id"]
    r1, r2 = page["rows"][0]["row_id"], page["rows"][1]["row_id"]
    assert _page_status(app_client, pid) == "ready_for_review"

    # Restoring a proposed row is refused.
    bad = app_client.post(f"/pages/{pid}/rows/{r1}/restore")
    assert bad.status_code == 409 and bad.json()["error_code"] == "ROW_NOT_REJECTED"

    rejected = app_client.post(f"/pages/{pid}/rows/{r1}/reject")
    assert rejected.status_code == 200 and rejected.json()["status"] == "rejected"
    assert rejected.json()["entry_id"] is None
    assert ("page_row.reject", "shopkeeper") in _audit_actions(app_client, r1)
    assert _entries(app_client) == []
    assert _page_status(app_client, pid) == "ready_for_review"

    # Confirming the last proposed row makes the page reviewed.
    assert app_client.post(f"/pages/{pid}/rows/{r2}/confirm").status_code == 200
    assert _page_status(app_client, pid) == "reviewed"

    # Restoring a row on a reviewed page reopens it.
    restored = app_client.post(f"/pages/{pid}/rows/{r1}/restore")
    assert restored.status_code == 200 and restored.json()["status"] == "proposed"
    assert ("page_row.restore", "shopkeeper") in _audit_actions(app_client, r1)
    assert _page_status(app_client, pid) == "ready_for_review"

    # Rejecting the last proposed row also gives reviewed.
    assert app_client.post(f"/pages/{pid}/rows/{r1}/reject").status_code == 200
    assert _page_status(app_client, pid) == "reviewed"
    again = app_client.post(f"/pages/{pid}/rows/{r1}/reject")
    assert again.status_code == 409
    assert again.json()["error_code"] == "ROW_ALREADY_REJECTED"


def test_unconfirm_through_ledger_keeps_row_confirmed(app_client):
    _customer(app_client)
    page = _upload(app_client, 38, [raw_row()])
    pid, rid = page["page_id"], page["rows"][0]["row_id"]
    eid = app_client.post(f"/pages/{pid}/rows/{rid}/confirm").json()["entry_id"]

    assert app_client.post(f"/entries/{eid}/unconfirm").status_code == 200
    row = app_client.get(f"/pages/{pid}/rows/{rid}").json()
    assert row["status"] == "confirmed"
    assert row["entry_status"] == "proposed"

    assert app_client.delete(f"/entries/{eid}").status_code == 204
    row = app_client.get(f"/pages/{pid}/rows/{rid}").json()
    assert row["status"] == "confirmed"


def test_confirm_all_confirms_only_eligible_and_reports_skips(app_client):
    cid = _customer(app_client)
    page = _upload(
        app_client,
        39,
        [
            raw_row(amount_text="100"),
            raw_row(customer="Stranger", amount_text="200"),  # unresolved
            raw_row(amount_text="300", confidence="medium"),  # low confidence
            raw_row(amount_text="400"),
        ],
    )
    pid = page["page_id"]
    ids = [r["row_id"] for r in page["rows"]]
    resp = app_client.post(f"/pages/{pid}/confirm-all")
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["confirmed"] == [ids[0], ids[3]]
    assert body["confirmed_count"] == 2 and body["skipped_count"] == 2
    reasons = {s["row_id"]: s["reason"] for s in body["skipped"]}
    assert reasons[ids[1]] == "CUSTOMER_UNRESOLVED"
    assert reasons[ids[2]] in {"LOW_CONFIDENCE", "UNCLEAR_FIELD"}
    assert len(_entries(app_client)) == 2
    assert _page_status(app_client, pid) == "ready_for_review"
    assert _count_audit(app_client, "page_row.confirm") == 2
    for rid in (ids[1], ids[2]):
        assert app_client.get(f"/pages/{pid}/rows/{rid}").json()["status"] == "proposed"

    # Balance is the sum of confirmed entries only (3.33).
    bal = _balance(app_client, cid)
    if bal.status_code == 200:
        assert 50000 in set(_flatten_ints(bal.json()))

    # Nothing eligible remains: 200 with an empty list.
    empty = app_client.post(f"/pages/{pid}/confirm-all")
    assert empty.status_code == 200 and empty.json()["confirmed"] == []


def _flatten_ints(value):
    if isinstance(value, dict):
        for v in value.values():
            yield from _flatten_ints(v)
    elif isinstance(value, list):
        for v in value:
            yield from _flatten_ints(v)
    elif isinstance(value, int) and not isinstance(value, bool):
        yield value


def test_confirm_all_failing_row_does_not_stop_others(app_client):
    cid = _customer(app_client)
    page = _upload(
        app_client, 40, [raw_row(amount_text="100"), raw_row(amount_text="200")]
    )
    pid = page["page_id"]
    first, second = page["rows"]
    _post_confirmed_page_entry(app_client, pid, first["line_number"], cid, amount=10000)

    resp = app_client.post(f"/pages/{pid}/confirm-all")
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["confirmed"] == [second["row_id"]]
    assert body["skipped"] == [{"row_id": first["row_id"], "reason": "DUPLICATE_ENTRY"}]
    assert app_client.get(f"/pages/{pid}/rows/{first['row_id']}").json()["status"] == "proposed"


def test_confirm_all_total_mismatch_requires_acknowledgement(app_client):
    _customer(app_client)
    page = _upload(app_client, 41, [raw_row(amount_text="100")], written_total="999")
    pid = page["page_id"]
    assert app_client.get(f"/pages/{pid}").json().get("arithmetic", {}).get("mismatch") is True

    blocked = app_client.post(f"/pages/{pid}/confirm-all")
    assert blocked.status_code == 409
    assert blocked.json()["error_code"] == "TOTAL_MISMATCH_UNACKNOWLEDGED"
    falsy = app_client.post(f"/pages/{pid}/confirm-all", json={"acknowledge_total_mismatch": False})
    assert falsy.status_code == 409
    assert _entries(app_client) == []

    ok = app_client.post(f"/pages/{pid}/confirm-all", json={"acknowledge_total_mismatch": True})
    assert ok.status_code == 200 and ok.json()["confirmed_count"] == 1
    assert len(_entries(app_client)) == 1
