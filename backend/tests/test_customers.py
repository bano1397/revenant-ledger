"""Unit tests for customer endpoints. Req 1.1-1.9.

Sections: CRUD (task 5.2), Aliases (task 5.4), Merge (task 5.6).
"""
import json

import pytest

from app.models.audit import AuditRecord
from app.models.entry import Entry


def _create(client, name="Ali") -> dict:
    r = client.post("/customers", json={"name": name})
    assert r.status_code == 201, r.text
    return r.json()


def _audits(db, record_id: str, action_type: str) -> list[AuditRecord]:
    db.expire_all()
    return (
        db.query(AuditRecord)
        .filter(AuditRecord.record_id == record_id, AuditRecord.action_type == action_type)
        .all()
    )


def _add_confirmed_entry(db, customer_id: str, entry_type="udhaar", amount=5000) -> None:
    db.add(
        Entry(
            customer_id=customer_id, entry_type=entry_type, amount_paisa=amount,
            entry_date="2025-11-01", status="confirmed", source="manual",
        )
    )
    db.commit()


# --- CRUD ---------------------------------------------------------------------


def test_create_customer(client):
    body = _create(client, "Ali")
    assert body["name"] == "Ali"
    assert body["deleted"] is False
    assert body["id"]
    assert body["created_at"]


def test_retrieve_customer_by_id(client):
    created = _create(client)
    r = client.get(f"/customers/{created['id']}")
    assert r.status_code == 200
    assert r.json()["id"] == created["id"]
    assert r.json()["name"] == "Ali"


def test_list_customers(client):
    a = _create(client, "Ali")
    b = _create(client, "Bilal")
    r = client.get("/customers")
    assert r.status_code == 200
    assert {c["id"] for c in r.json()} == {a["id"], b["id"]}


def test_update_customer_name(client):
    created = _create(client, "Ali")
    r = client.patch(f"/customers/{created['id']}", json={"name": "Ali Khan"})
    assert r.status_code == 200
    assert r.json()["name"] == "Ali Khan"
    assert client.get(f"/customers/{created['id']}").json()["name"] == "Ali Khan"


def test_delete_customer_zero_balance(client):
    created = _create(client)
    r = client.delete(f"/customers/{created['id']}")
    assert r.status_code == 204
    assert client.get(f"/customers/{created['id']}").status_code == 404


@pytest.mark.parametrize("bad_name", ["", "   ", "\t\n"])
def test_create_rejects_empty_or_whitespace_name(client, bad_name):
    r = client.post("/customers", json={"name": bad_name})
    assert r.status_code == 422


@pytest.mark.parametrize("bad_name", ["", "   "])
def test_update_rejects_empty_or_whitespace_name(client, bad_name):
    created = _create(client)
    r = client.patch(f"/customers/{created['id']}", json={"name": bad_name})
    assert r.status_code == 422
    assert client.get(f"/customers/{created['id']}").json()["name"] == "Ali"


def test_delete_non_zero_balance_without_force_conflicts(client, db):
    created = _create(client)
    _add_confirmed_entry(db, created["id"], "udhaar", 5000)
    r = client.delete(f"/customers/{created['id']}")
    assert r.status_code == 409
    body = r.json()
    assert body["error_code"] == "NON_ZERO_BALANCE"
    assert "5000" in body["message"]
    # Still present
    assert client.get(f"/customers/{created['id']}").status_code == 200


def test_delete_non_zero_balance_with_force(client, db):
    created = _create(client)
    _add_confirmed_entry(db, created["id"], "udhaar", 5000)
    r = client.delete(f"/customers/{created['id']}?force=true")
    assert r.status_code == 204
    assert client.get(f"/customers/{created['id']}").status_code == 404


def test_retrieve_nonexistent_customer(client):
    r = client.get("/customers/does-not-exist")
    assert r.status_code == 404
    assert r.json()["error_code"] == "CUSTOMER_NOT_FOUND"


def test_soft_deleted_customer_excluded_from_list(client):
    keep = _create(client, "Ali")
    gone = _create(client, "Bilal")
    assert client.delete(f"/customers/{gone['id']}").status_code == 204
    ids = [c["id"] for c in client.get("/customers").json()]
    assert ids == [keep["id"]]


def test_audit_record_on_create(client, db):
    created = _create(client)
    records = _audits(db, created["id"], "customer.create")
    assert len(records) == 1
    rec = records[0]
    assert rec.record_type == "customer"
    assert rec.snapshot_before is None
    after = json.loads(rec.snapshot_after)
    assert after["name"] == "Ali"
    assert after["deleted"] is False


def test_audit_record_on_update(client, db):
    created = _create(client, "Ali")
    client.patch(f"/customers/{created['id']}", json={"name": "Ali Khan"})
    records = _audits(db, created["id"], "customer.update")
    assert len(records) == 1
    assert json.loads(records[0].snapshot_before)["name"] == "Ali"
    assert json.loads(records[0].snapshot_after)["name"] == "Ali Khan"


def test_audit_record_on_delete(client, db):
    created = _create(client)
    client.delete(f"/customers/{created['id']}")
    records = _audits(db, created["id"], "customer.delete")
    assert len(records) == 1
    assert json.loads(records[0].snapshot_before)["deleted"] is False
    assert json.loads(records[0].snapshot_after)["deleted"] is True


# --- Aliases ------------------------------------------------------------------
# Req 2.1, 2.2


def _add_alias(client, customer_id: str, alias="Ali bhai") -> dict:
    r = client.post(f"/customers/{customer_id}/aliases", json={"alias": alias})
    assert r.status_code == 201, r.text
    return r.json()


def test_add_alias_stored_and_audited(client, db):
    cust = _create(client)
    body = _add_alias(client, cust["id"], "Ali bhai")
    assert body["alias"] == "Ali bhai"
    assert body["customer_id"] == cust["id"]
    assert body["id"]

    listed = client.get(f"/customers/{cust['id']}/aliases").json()
    assert [a["id"] for a in listed] == [body["id"]]

    records = _audits(db, body["id"], "alias.create")
    assert len(records) == 1
    assert records[0].record_type == "alias"
    assert records[0].snapshot_before is None
    assert json.loads(records[0].snapshot_after)["alias"] == "Ali bhai"


def test_list_aliases_for_customer_only(client):
    a = _create(client, "Ali")
    b = _create(client, "Bilal")
    a1 = _add_alias(client, a["id"], "Ali bhai")
    a2 = _add_alias(client, a["id"], "علی")
    _add_alias(client, b["id"], "Billu")

    r = client.get(f"/customers/{a['id']}/aliases")
    assert r.status_code == 200
    assert {x["id"] for x in r.json()} == {a1["id"], a2["id"]}


def test_list_aliases_empty(client):
    cust = _create(client)
    r = client.get(f"/customers/{cust['id']}/aliases")
    assert r.status_code == 200
    assert r.json() == []


def test_delete_alias_removed_and_audited(client, db):
    cust = _create(client)
    alias = _add_alias(client, cust["id"], "Ali bhai")

    r = client.delete(f"/customers/{cust['id']}/aliases/{alias['id']}")
    assert r.status_code == 204
    assert client.get(f"/customers/{cust['id']}/aliases").json() == []

    records = _audits(db, alias["id"], "alias.delete")
    assert len(records) == 1
    assert json.loads(records[0].snapshot_before)["alias"] == "Ali bhai"
    assert records[0].snapshot_after is None


def test_add_duplicate_alias_conflicts(client):
    cust = _create(client)
    _add_alias(client, cust["id"], "Ali bhai")
    r = client.post(f"/customers/{cust['id']}/aliases", json={"alias": "Ali bhai"})
    assert r.status_code == 409
    assert r.json()["error_code"] == "ALIAS_ALREADY_EXISTS"
    assert len(client.get(f"/customers/{cust['id']}/aliases").json()) == 1


def test_add_alias_to_nonexistent_customer(client):
    r = client.post("/customers/does-not-exist/aliases", json={"alias": "Ali bhai"})
    assert r.status_code == 404
    assert r.json()["error_code"] == "CUSTOMER_NOT_FOUND"


@pytest.mark.parametrize("bad_alias", ["", "   ", "\t\n"])
def test_add_alias_rejects_blank(client, bad_alias):
    cust = _create(client)
    r = client.post(f"/customers/{cust['id']}/aliases", json={"alias": bad_alias})
    assert r.status_code == 422
    assert client.get(f"/customers/{cust['id']}/aliases").json() == []


def test_delete_alias_via_wrong_customer_not_found(client):
    owner = _create(client, "Ali")
    other = _create(client, "Bilal")
    alias = _add_alias(client, owner["id"], "Ali bhai")

    r = client.delete(f"/customers/{other['id']}/aliases/{alias['id']}")
    assert r.status_code == 404
    assert r.json()["error_code"] == "ALIAS_NOT_FOUND"
    # Alias still belongs to the owner
    assert len(client.get(f"/customers/{owner['id']}/aliases").json()) == 1


# --- Merge --------------------------------------------------------------------
# Req 2.3, 2.4


def _merge(client, source_id: str, target_id: str, body_source_id: str | None = None):
    return client.post(
        f"/customers/{source_id}/merge",
        json={
            "source_customer_id": body_source_id or source_id,
            "target_customer_id": target_id,
        },
    )


def _entries_of(db, customer_id: str) -> list[Entry]:
    db.expire_all()
    return db.query(Entry).filter(Entry.customer_id == customer_id).all()


def _balance(db, customer_id: str) -> int:
    from datetime import date

    from app.services.balance import compute_balance_and_overdue

    db.expire_all()
    return compute_balance_and_overdue(customer_id, db, date.today()).balance_paisa


def test_merge_reassigns_entries_and_soft_deletes_source(client, db):
    source = _create(client, "Ali")
    target = _create(client, "Ali Khan")
    _add_confirmed_entry(db, source["id"], "udhaar", 5000)
    _add_confirmed_entry(db, source["id"], "jama", 1000)
    _add_confirmed_entry(db, target["id"], "udhaar", 2000)

    r = _merge(client, source["id"], target["id"])
    assert r.status_code == 200, r.text
    assert r.json()["id"] == target["id"]

    assert client.get(f"/customers/{source['id']}").status_code == 404
    assert len(_entries_of(db, target["id"])) == 3
    assert _entries_of(db, source["id"]) == []
    assert _balance(db, target["id"]) == (5000 - 1000) + 2000


def test_merge_does_not_move_soft_deleted_entries(client, db):
    source = _create(client, "Ali")
    target = _create(client, "Ali Khan")
    _add_confirmed_entry(db, source["id"], "udhaar", 5000)
    _add_confirmed_entry(db, source["id"], "udhaar", 7000)
    gone = db.query(Entry).filter(Entry.amount_paisa == 7000).one()
    gone.deleted = True
    db.commit()
    gone_id = gone.id

    assert _merge(client, source["id"], target["id"]).status_code == 200

    db.expire_all()
    assert db.get(Entry, gone_id).customer_id == source["id"]
    assert [e.amount_paisa for e in _entries_of(db, target["id"])] == [5000]
    assert _balance(db, target["id"]) == 5000
    assert _audits(db, gone_id, "entry.reassign") == []


def test_merge_reassigns_aliases_and_drops_duplicates(client):
    source = _create(client, "Ali")
    target = _create(client, "Ali Khan")
    _add_alias(client, source["id"], "Ali bhai")
    _add_alias(client, source["id"], "علی")
    _add_alias(client, target["id"], "Ali bhai")  # duplicate of a source alias

    assert _merge(client, source["id"], target["id"]).status_code == 200

    aliases = client.get(f"/customers/{target['id']}/aliases").json()
    assert sorted(a["alias"] for a in aliases) == ["Ali bhai", "علی"]
    assert all(a["customer_id"] == target["id"] for a in aliases)


def test_merge_writes_audit_records(client, db):
    source = _create(client, "Ali")
    target = _create(client, "Ali Khan")
    _add_confirmed_entry(db, source["id"], "udhaar", 5000)
    entry = db.query(Entry).filter(Entry.customer_id == source["id"]).one()
    entry_id = entry.id
    moved_alias = _add_alias(client, source["id"], "Ali bhai")
    dup_source_alias = _add_alias(client, source["id"], "Ali sahib")
    _add_alias(client, target["id"], "Ali sahib")

    assert _merge(client, source["id"], target["id"]).status_code == 200

    e_recs = _audits(db, entry_id, "entry.reassign")
    assert len(e_recs) == 1
    assert e_recs[0].actor == "system"
    assert e_recs[0].record_type == "entry"
    assert json.loads(e_recs[0].snapshot_before)["customer_id"] == source["id"]
    assert json.loads(e_recs[0].snapshot_after)["customer_id"] == target["id"]

    a_recs = _audits(db, moved_alias["id"], "alias.reassign")
    assert len(a_recs) == 1
    assert a_recs[0].actor == "system"
    assert json.loads(a_recs[0].snapshot_after)["customer_id"] == target["id"]

    dup_recs = _audits(db, dup_source_alias["id"], "alias.reassign")
    assert len(dup_recs) == 1
    assert dup_recs[0].actor == "system"
    assert dup_recs[0].snapshot_after is None

    t_recs = _audits(db, target["id"], "customer.merge_target")
    assert len(t_recs) == 1
    assert t_recs[0].actor == "system"
    assert json.loads(t_recs[0].snapshot_after)["merged_from"] == source["id"]


def test_merge_self_rejected(client):
    cust = _create(client)
    r = _merge(client, cust["id"], cust["id"])
    assert r.status_code == 400
    assert r.json()["error_code"] == "SELF_MERGE"
    assert client.get(f"/customers/{cust['id']}").status_code == 200


def test_merge_nonexistent_source(client):
    target = _create(client)
    r = _merge(client, "missing-source", target["id"])
    assert r.status_code == 404
    assert r.json()["error_code"] == "CUSTOMER_NOT_FOUND"


def test_merge_nonexistent_target(client):
    source = _create(client)
    r = _merge(client, source["id"], "missing-target")
    assert r.status_code == 404
    assert r.json()["error_code"] == "CUSTOMER_NOT_FOUND"
    assert client.get(f"/customers/{source['id']}").status_code == 200


def test_merge_body_source_mismatch(client):
    source = _create(client, "Ali")
    target = _create(client, "Ali Khan")
    other = _create(client, "Bilal")
    r = _merge(client, source["id"], target["id"], body_source_id=other["id"])
    assert r.status_code == 400
    assert r.json()["error_code"] == "MERGE_SOURCE_MISMATCH"
    assert client.get(f"/customers/{source['id']}").status_code == 200


def test_merge_duplicate_confirmed_photo_entry_rolls_back(client, db):
    source = _create(client, "Ali")
    target = _create(client, "Ali Khan")
    for cid in (source["id"], target["id"]):
        db.add(
            Entry(
                customer_id=cid, entry_type="udhaar", amount_paisa=5000,
                entry_date="2025-11-01", status="confirmed", source="page:p1:row1",
            )
        )
    db.commit()
    alias = _add_alias(client, source["id"], "Ali bhai")
    src_entry_id = db.query(Entry).filter(Entry.customer_id == source["id"]).one().id

    r = _merge(client, source["id"], target["id"])
    assert r.status_code == 409
    assert r.json()["error_code"] == "DUPLICATE_ENTRY"

    # Nothing changed: source alive, entry and alias still on source, no audits.
    assert client.get(f"/customers/{source['id']}").status_code == 200
    assert len(_entries_of(db, source["id"])) == 1
    assert len(_entries_of(db, target["id"])) == 1
    assert [a["id"] for a in client.get(f"/customers/{source['id']}/aliases").json()] == [
        alias["id"]
    ]
    assert _audits(db, src_entry_id, "entry.reassign") == []
    assert _audits(db, alias["id"], "alias.reassign") == []
    assert _audits(db, target["id"], "customer.merge_target") == []
