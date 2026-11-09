"""Unit tests for the audit trail (Req 9) and error responses (Req 10)."""
import json

import pytest

from app.models.audit import AuditRecord

TODAY = "2024-11-01"


# --- helpers -----------------------------------------------------------------


def make_customer(client, name="Ali"):
    r = client.post("/customers", json={"name": name})
    assert r.status_code == 201
    return r.json()["id"]


def entry_body(customer_id, **over):
    body = {
        "customer_id": customer_id,
        "amount_paisa": 50000,
        "entry_type": "udhaar",
        "entry_date": TODAY,
        "source": "manual",
    }
    body.update(over)
    return body


def photo_body(customer_id, **over):
    return entry_body(
        customer_id,
        source="page:p1",
        confidence_amount="high",
        confidence_type="high",
        confidence_date="high",
        **over,
    )


def make_entry(client, customer_id, **over):
    r = client.post("/entries", json=entry_body(customer_id, **over))
    assert r.status_code == 201, r.text
    return r.json()["id"]


def make_photo_entry(client, customer_id, **over):
    r = client.post("/entries", json=photo_body(customer_id, **over))
    assert r.status_code == 201, r.text
    return r.json()["id"]


def entry_trail(client, entry_id):
    r = client.get(f"/entries/{entry_id}/audit")
    assert r.status_code == 200
    return r.json()


def customer_trail(client, customer_id):
    r = client.get(f"/customers/{customer_id}/audit")
    assert r.status_code == 200
    return r.json()


def actions(trail):
    return [a["action_type"] for a in trail]


def find(trail, action_type):
    matches = [a for a in trail if a["action_type"] == action_type]
    assert len(matches) == 1, f"{action_type} x{len(matches)} in {actions(trail)}"
    return matches[0]


def snap(value):
    return json.loads(value) if value is not None else None


def db_records(db, action_type, record_id):
    db.expire_all()
    return (
        db.query(AuditRecord)
        .filter(
            AuditRecord.action_type == action_type,
            AuditRecord.record_id == record_id,
        )
        .all()
    )


# --- one audit record per action type ----------------------------------------


def test_customer_create_audit(client, db):
    cid = make_customer(client, "Ali")
    rec = find(customer_trail(client, cid), "customer.create")
    assert rec["record_type"] == "customer"
    assert rec["record_id"] == cid
    assert rec["actor"] == "shopkeeper"
    assert snap(rec["snapshot_before"]) is None
    after = snap(rec["snapshot_after"])
    assert after["id"] == cid and after["name"] == "Ali" and after["deleted"] is False
    assert len(db_records(db, "customer.create", cid)) == 1


def test_customer_update_audit(client, db):
    cid = make_customer(client, "Ali")
    assert client.patch(f"/customers/{cid}", json={"name": "Ali Khan"}).status_code == 200
    rec = find(customer_trail(client, cid), "customer.update")
    assert snap(rec["snapshot_before"])["name"] == "Ali"
    assert snap(rec["snapshot_after"])["name"] == "Ali Khan"
    assert len(db_records(db, "customer.update", cid)) == 1


def test_customer_delete_audit(client, db):
    cid = make_customer(client)
    assert client.delete(f"/customers/{cid}").status_code == 204
    rec = find(customer_trail(client, cid), "customer.delete")
    assert snap(rec["snapshot_before"])["deleted"] is False
    assert snap(rec["snapshot_after"])["deleted"] is True
    assert len(db_records(db, "customer.delete", cid)) == 1


def test_alias_create_and_delete_audit(client, db):
    cid = make_customer(client)
    r = client.post(f"/customers/{cid}/aliases", json={"alias": "Aly"})
    assert r.status_code == 201
    alias_id = r.json()["id"]
    assert client.delete(f"/customers/{cid}/aliases/{alias_id}").status_code == 204

    (create,) = db_records(db, "alias.create", alias_id)
    assert create.record_type == "alias" and create.actor == "shopkeeper"
    assert create.snapshot_before is None
    after = json.loads(create.snapshot_after)
    assert after["alias"] == "Aly" and after["customer_id"] == cid

    (delete,) = db_records(db, "alias.delete", alias_id)
    assert delete.snapshot_after is None
    before = json.loads(delete.snapshot_before)
    assert before["alias"] == "Aly" and before["id"] == alias_id


def test_entry_create_audit(client, db):
    cid = make_customer(client)
    eid = make_entry(client, cid)
    rec = find(entry_trail(client, eid), "entry.create")
    assert rec["record_type"] == "entry" and rec["record_id"] == eid
    assert snap(rec["snapshot_before"]) is None
    after = snap(rec["snapshot_after"])
    assert after["status"] == "proposed"
    assert after["amount_paisa"] == 50000
    assert len(db_records(db, "entry.create", eid)) == 1


def test_entry_create_confirmed_audit(client, db):
    cid = make_customer(client)
    eid = make_entry(client, cid, initial_status="confirmed")
    trail = entry_trail(client, eid)
    assert actions(trail) == ["entry.create_confirmed"]
    assert snap(trail[0]["snapshot_after"])["status"] == "confirmed"
    assert len(db_records(db, "entry.create_confirmed", eid)) == 1


def test_entry_confirm_and_unconfirm_audit(client, db):
    cid = make_customer(client)
    eid = make_photo_entry(client, cid)
    assert client.post(f"/entries/{eid}/confirm").status_code == 200
    assert client.post(f"/entries/{eid}/unconfirm").status_code == 200
    trail = entry_trail(client, eid)
    assert actions(trail) == ["entry.create", "entry.confirm", "entry.unconfirm"]

    confirm = find(trail, "entry.confirm")
    assert snap(confirm["snapshot_before"])["status"] == "proposed"
    assert snap(confirm["snapshot_after"])["status"] == "confirmed"
    unconfirm = find(trail, "entry.unconfirm")
    assert snap(unconfirm["snapshot_before"])["status"] == "confirmed"
    assert snap(unconfirm["snapshot_after"])["status"] == "proposed"
    assert len(db_records(db, "entry.confirm", eid)) == 1
    assert len(db_records(db, "entry.unconfirm", eid)) == 1


def test_entry_update_audit(client, db):
    cid = make_customer(client)
    eid = make_entry(client, cid)
    r = client.patch(f"/entries/{eid}", json={"amount_paisa": 7500})
    assert r.status_code == 200
    rec = find(entry_trail(client, eid), "entry.update")
    assert snap(rec["snapshot_before"])["amount_paisa"] == 50000
    assert snap(rec["snapshot_after"])["amount_paisa"] == 7500
    assert len(db_records(db, "entry.update", eid)) == 1


def test_entry_delete_audit(client, db):
    cid = make_customer(client)
    eid = make_entry(client, cid)
    assert client.delete(f"/entries/{eid}").status_code == 204
    rec = find(entry_trail(client, eid), "entry.delete")
    assert snap(rec["snapshot_before"])["deleted"] is False
    assert snap(rec["snapshot_after"])["deleted"] is True
    assert len(db_records(db, "entry.delete", eid)) == 1


def test_merge_cascade_audit(client, db):
    src = make_customer(client, "Ali")
    tgt = make_customer(client, "Ali Khan")
    eid = make_entry(client, src)
    r = client.post(f"/customers/{src}/aliases", json={"alias": "Aly"})
    alias_id = r.json()["id"]

    r = client.post(
        f"/customers/{src}/merge",
        json={"source_customer_id": src, "target_customer_id": tgt},
    )
    assert r.status_code == 200

    # entry.reassign: visible through the entry trail, actor "system"
    reassign = find(entry_trail(client, eid), "entry.reassign")
    assert reassign["actor"] == "system"
    assert snap(reassign["snapshot_before"])["customer_id"] == src
    assert snap(reassign["snapshot_after"])["customer_id"] == tgt

    # alias.reassign: no alias trail endpoint, verify in the DB
    (alias_rec,) = db_records(db, "alias.reassign", alias_id)
    assert alias_rec.actor == "system" and alias_rec.record_type == "alias"
    assert json.loads(alias_rec.snapshot_before)["customer_id"] == src
    assert json.loads(alias_rec.snapshot_after)["customer_id"] == tgt

    # customer.merge_target on target, customer.delete on (soft-deleted) source
    merge_rec = find(customer_trail(client, tgt), "customer.merge_target")
    assert merge_rec["actor"] == "system"
    assert snap(merge_rec["snapshot_after"])["merged_from"] == src
    src_delete = find(customer_trail(client, src), "customer.delete")
    assert src_delete["actor"] == "system"
    assert snap(src_delete["snapshot_after"])["deleted"] is True


def test_every_design_action_type_is_exercised(client, db):
    """Drive one scenario touching all 14 design action types; check the DB."""
    a = make_customer(client, "A")
    b = make_customer(client, "B")
    client.patch(f"/customers/{a}", json={"name": "A2"})
    alias_id = client.post(f"/customers/{a}/aliases", json={"alias": "x"}).json()["id"]
    client.post(f"/customers/{a}/aliases", json={"alias": "y"})
    client.delete(f"/customers/{a}/aliases/{alias_id}")
    e1 = make_entry(client, a)
    make_entry(client, a, initial_status="confirmed")
    p = make_photo_entry(client, a)
    client.post(f"/entries/{p}/confirm")
    client.post(f"/entries/{p}/unconfirm")
    client.patch(f"/entries/{e1}", json={"notes": "n"})
    e_del = make_entry(client, a)
    client.delete(f"/entries/{e_del}")
    client.post(
        f"/customers/{a}/merge",
        json={"source_customer_id": a, "target_customer_id": b},
    )
    seen = {row[0] for row in db.query(AuditRecord.action_type).distinct().all()}
    expected = {
        "customer.create", "customer.update", "customer.delete",
        "customer.merge_target", "alias.create", "alias.delete",
        "alias.reassign", "entry.create", "entry.create_confirmed",
        "entry.confirm", "entry.unconfirm", "entry.update", "entry.delete",
        "entry.reassign",
    }
    assert expected <= seen


# --- snapshots ---------------------------------------------------------------


def test_update_snapshots_capture_every_changed_field(client):
    cid = make_customer(client)
    eid = make_entry(client, cid)
    r = client.patch(
        f"/entries/{eid}",
        json={
            "amount_paisa": 1234,
            "entry_type": "jama",
            "entry_date": "2024-11-15",
            "notes": "paid",
        },
    )
    assert r.status_code == 200
    rec = find(entry_trail(client, eid), "entry.update")
    before, after = snap(rec["snapshot_before"]), snap(rec["snapshot_after"])
    assert (before["amount_paisa"], after["amount_paisa"]) == (50000, 1234)
    assert (before["entry_type"], after["entry_type"]) == ("udhaar", "jama")
    assert (before["entry_date"], after["entry_date"]) == (TODAY, "2024-11-15")
    assert (before["notes"], after["notes"]) == (None, "paid")
    # unchanged fields identical on both sides
    for key in ("id", "customer_id", "source", "status", "deleted"):
        assert before[key] == after[key]
    # money is integer, never float
    assert isinstance(before["amount_paisa"], int)
    assert isinstance(after["amount_paisa"], int)


def test_entry_snapshot_contains_all_documented_keys(client):
    cid = make_customer(client)
    eid = make_entry(client, cid)
    after = snap(entry_trail(client, eid)[0]["snapshot_after"])
    assert set(after) == {
        "id", "customer_id", "amount_paisa", "entry_type", "entry_date",
        "source", "status", "notes", "deleted",
    }
    assert after["entry_type"] == "udhaar" and after["source"] == "manual"


# --- immutability / route surface -------------------------------------------


@pytest.mark.parametrize("method", ["post", "put", "patch", "delete"])
def test_trail_endpoints_reject_write_methods(client, method):
    cid = make_customer(client)
    eid = make_entry(client, cid)
    for path in (f"/entries/{eid}/audit", f"/customers/{cid}/audit"):
        r = getattr(client, method)(path)
        assert r.status_code == 405
        assert set(r.json()) == {"error_code", "message"}


@pytest.mark.parametrize("method", ["get", "post", "put", "patch", "delete"])
@pytest.mark.parametrize("path", ["/audit_records", "/audit_records/abc", "/audit", "/audit/abc"])
def test_no_audit_collection_routes(client, method, path):
    r = getattr(client, method)(path)
    assert r.status_code == 404
    assert set(r.json()) == {"error_code", "message"}


# --- record shape and ordering ----------------------------------------------


def test_full_audit_record_shape(client):
    cid = make_customer(client)
    rec = customer_trail(client, cid)[0]
    assert set(rec) == {
        "id", "action_type", "record_id", "record_type", "actor",
        "timestamp", "snapshot_before", "snapshot_after",
    }
    assert rec["id"] and rec["action_type"] == "customer.create"
    assert rec["record_id"] == cid and rec["record_type"] == "customer"
    assert rec["actor"] == "shopkeeper"
    assert rec["timestamp"]
    assert isinstance(rec["snapshot_after"], str)  # JSON string
    assert rec["snapshot_before"] is None


def test_trail_is_chronological_and_scoped(client):
    cid = make_customer(client)
    eid = make_entry(client, cid)
    other = make_entry(client, cid)
    client.patch(f"/entries/{eid}", json={"amount_paisa": 1})
    client.post(f"/entries/{eid}/confirm")
    client.delete(f"/entries/{eid}")
    trail = entry_trail(client, eid)
    assert actions(trail) == [
        "entry.create", "entry.update", "entry.confirm", "entry.delete",
    ]
    stamps = [a["timestamp"] for a in trail]
    assert stamps == sorted(stamps)
    assert all(a["record_id"] == eid and a["record_type"] == "entry" for a in trail)
    assert actions(entry_trail(client, other)) == ["entry.create"]
    # Entry actions are not in the customer's trail
    assert actions(customer_trail(client, cid)) == ["customer.create"]


# --- soft-deleted and missing records ---------------------------------------


def test_soft_deleted_entry_trail_still_viewable(client):
    cid = make_customer(client)
    eid = make_entry(client, cid)
    client.delete(f"/entries/{eid}")
    assert client.get(f"/entries/{eid}").status_code == 404
    assert actions(entry_trail(client, eid)) == ["entry.create", "entry.delete"]


def test_soft_deleted_customer_trail_still_viewable(client):
    cid = make_customer(client)
    client.delete(f"/customers/{cid}")
    assert client.get(f"/customers/{cid}").status_code == 404
    assert actions(customer_trail(client, cid)) == ["customer.create", "customer.delete"]


def test_missing_entry_trail_404(client):
    r = client.get("/entries/nope/audit")
    assert r.status_code == 404
    assert r.json()["error_code"] == "ENTRY_NOT_FOUND"


def test_missing_customer_trail_404(client):
    r = client.get("/customers/nope/audit")
    assert r.status_code == 404
    assert r.json()["error_code"] == "CUSTOMER_NOT_FOUND"


# --- audit is not written on failed operations -------------------------------


def test_failed_operations_write_no_audit(client, db):
    cid = make_customer(client)
    eid = make_entry(client, cid, initial_status="confirmed")
    before = db.query(AuditRecord).count()
    assert client.post(f"/entries/{eid}/confirm").status_code == 409
    assert client.patch(f"/entries/{eid}", json={"amount_paisa": 0}).status_code == 422
    assert client.post(f"/entries/{eid}/unconfirm").status_code == 409
    assert db.query(AuditRecord).count() == before


# --- error responses (Req 10) ------------------------------------------------


def _assert_error(r, status, code):
    assert r.status_code == status, r.text
    body = r.json()
    assert set(body) == {"error_code", "message"}
    assert body["error_code"] == code
    assert isinstance(body["message"], str) and body["message"]
    assert "Traceback" not in r.text and 'File "' not in r.text


def test_error_codes_not_found(client):
    _assert_error(client.get("/customers/nope"), 404, "CUSTOMER_NOT_FOUND")
    _assert_error(client.get("/entries/nope"), 404, "ENTRY_NOT_FOUND")
    cid = make_customer(client)
    _assert_error(
        client.delete(f"/customers/{cid}/aliases/nope"), 404, "ALIAS_NOT_FOUND"
    )
    _assert_error(
        client.post("/entries", json=entry_body("nope")), 404, "CUSTOMER_NOT_FOUND"
    )


def test_error_code_non_zero_balance(client):
    cid = make_customer(client)
    make_entry(client, cid, initial_status="confirmed")
    _assert_error(client.delete(f"/customers/{cid}"), 409, "NON_ZERO_BALANCE")


def test_error_code_self_merge(client):
    cid = make_customer(client)
    r = client.post(
        f"/customers/{cid}/merge",
        json={"source_customer_id": cid, "target_customer_id": cid},
    )
    _assert_error(r, 400, "SELF_MERGE")


def test_error_codes_confirm_state_machine(client):
    cid = make_customer(client)
    manual = make_entry(client, cid, initial_status="confirmed")
    _assert_error(client.post(f"/entries/{manual}/confirm"), 409, "ALREADY_CONFIRMED")
    _assert_error(client.post(f"/entries/{manual}/unconfirm"), 409, "MANUAL_UNCONFIRM")

    photo = make_photo_entry(client, cid)
    _assert_error(client.post(f"/entries/{photo}/unconfirm"), 409, "ALREADY_PROPOSED")


def test_error_code_duplicate_entry(client):
    cid = make_customer(client)
    first = make_photo_entry(client, cid)
    second = make_photo_entry(client, cid)
    assert client.post(f"/entries/{first}/confirm").status_code == 200
    _assert_error(client.post(f"/entries/{second}/confirm"), 409, "DUPLICATE_ENTRY")


def test_error_codes_validation(client):
    cid = make_customer(client)
    _assert_error(
        client.post("/entries", json=entry_body(cid, entry_date="01-11-2024")),
        422, "INVALID_DATE_FORMAT",
    )
    _assert_error(
        client.post("/entries", json=entry_body(cid, entry_date="2024-02-31")),
        422, "INVALID_DATE_FORMAT",
    )
    _assert_error(
        client.post("/entries", json=entry_body(cid, amount_paisa=0)),
        422, "INVALID_AMOUNT",
    )
    _assert_error(
        client.post("/entries", json=entry_body(cid, amount_paisa=-5)),
        422, "INVALID_AMOUNT",
    )
    _assert_error(
        client.post("/entries", json=entry_body(cid, amount_paisa=100.5)),
        422, "FLOAT_MONEY_VALUE",
    )
    body = entry_body(cid)
    del body["amount_paisa"]
    _assert_error(client.post("/entries", json=body), 422, "MISSING_REQUIRED_FIELD")
    _assert_error(
        client.post("/customers", json={}), 422, "MISSING_REQUIRED_FIELD"
    )


def test_error_codes_invalid_month(client):
    _assert_error(client.get("/summary"), 422, "INVALID_MONTH_FORMAT")
    _assert_error(
        client.get("/summary", params={"year": 2024, "month": 13}),
        422, "INVALID_MONTH_FORMAT",
    )
    _assert_error(
        client.get("/summary", params={"year": "abc", "month": 1}),
        422, "INVALID_MONTH_FORMAT",
    )


def test_error_codes_implementation_extras(client):
    """Codes used by the implementation that are not in the design table."""
    a = make_customer(client, "A")
    b = make_customer(client, "B")
    assert client.post(f"/customers/{a}/aliases", json={"alias": "x"}).status_code == 201
    _assert_error(
        client.post(f"/customers/{a}/aliases", json={"alias": "x"}),
        409, "ALIAS_ALREADY_EXISTS",
    )
    _assert_error(
        client.post(
            f"/customers/{a}/merge",
            json={"source_customer_id": b, "target_customer_id": a},
        ),
        400, "MERGE_SOURCE_MISMATCH",
    )


def test_soft_deleted_customer_for_new_entry_maps_to_customer_not_found(client):
    """Design lists CUSTOMER_DELETED (404); implementation returns CUSTOMER_NOT_FOUND."""
    cid = make_customer(client)
    client.delete(f"/customers/{cid}")
    _assert_error(
        client.post("/entries", json=entry_body(cid)), 404, "CUSTOMER_NOT_FOUND"
    )


def test_unknown_route_and_wrong_method_have_error_shape(client):
    _assert_error(client.get("/nope"), 404, "NOT_FOUND")
    _assert_error(client.put("/customers"), 405, "METHOD_NOT_ALLOWED")
