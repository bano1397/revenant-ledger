"""Unit tests for entry endpoints. Req 3, 6, 11.

Sections: Creation and listing (task 7.2), Edit and soft-delete (task 7.4),
Confirm/reject (task 7.6).
"""
import pytest

from app.models.audit import AuditRecord


# --- Shared helpers -----------------------------------------------------------


def _create_customer(client, name="Ali") -> dict:
    r = client.post("/customers", json={"name": name})
    assert r.status_code == 201, r.text
    return r.json()


def _entry_payload(customer_id: str, **overrides) -> dict:
    payload = {
        "customer_id": customer_id,
        "amount_paisa": 5000,
        "entry_type": "udhaar",
        "entry_date": "2025-11-01",
        "source": "manual",
    }
    payload.update(overrides)
    return payload


def _photo_payload(customer_id: str, **overrides) -> dict:
    return _entry_payload(
        customer_id,
        source="photo",
        confidence_amount="high",
        confidence_type="medium",
        confidence_date="low",
        **overrides,
    )


def _create_entry(client, customer_id: str, **overrides) -> dict:
    r = client.post("/entries", json=_entry_payload(customer_id, **overrides))
    assert r.status_code == 201, r.text
    return r.json()


def _audits(db, record_id: str, action_type: str) -> list[AuditRecord]:
    db.expire_all()
    return (
        db.query(AuditRecord)
        .filter(AuditRecord.record_id == record_id, AuditRecord.action_type == action_type)
        .all()
    )


# --- Creation and listing -----------------------------------------------------


def test_photo_entry_is_proposed(client):
    c = _create_customer(client)
    r = client.post("/entries", json=_photo_payload(c["id"]))
    assert r.status_code == 201
    body = r.json()
    assert body["status"] == "proposed"
    assert body["confidence_amount"] == "high"
    assert body["confidence_type"] == "medium"
    assert body["confidence_date"] == "low"


@pytest.mark.parametrize("initial", ["proposed", "confirmed"])
def test_photo_entry_ignores_initial_status(client, db, initial):
    c = _create_customer(client)
    r = client.post("/entries", json=_photo_payload(c["id"], initial_status=initial))
    assert r.status_code == 201
    body = r.json()
    assert body["status"] == "proposed"
    assert len(_audits(db, body["id"], "entry.create")) == 1
    assert _audits(db, body["id"], "entry.create_confirmed") == []


def test_manual_entry_defaults_to_proposed(client, db):
    c = _create_customer(client)
    body = _create_entry(client, c["id"])
    assert body["status"] == "proposed"
    assert body["source"] == "manual"
    assert len(_audits(db, body["id"], "entry.create")) == 1
    assert _audits(db, body["id"], "entry.create_confirmed") == []


def test_manual_entry_confirmed(client, db):
    c = _create_customer(client)
    body = _create_entry(client, c["id"], initial_status="confirmed")
    assert body["status"] == "confirmed"
    assert len(_audits(db, body["id"], "entry.create_confirmed")) == 1
    assert _audits(db, body["id"], "entry.create") == []


@pytest.mark.parametrize("missing", ["confidence_amount", "confidence_type", "confidence_date"])
def test_photo_entry_missing_confidence_rejected(client, missing):
    c = _create_customer(client)
    payload = _photo_payload(c["id"])
    del payload[missing]
    assert client.post("/entries", json=payload).status_code == 422


def test_photo_entry_without_any_confidence_rejected(client):
    c = _create_customer(client)
    payload = _entry_payload(c["id"], source="photo")
    assert client.post("/entries", json=payload).status_code == 422


@pytest.mark.parametrize("bad_amount", [0, -1, -5000, 100.5, 100.0, "100"])
def test_invalid_amount_rejected(client, bad_amount):
    c = _create_customer(client)
    r = client.post("/entries", json=_entry_payload(c["id"], amount_paisa=bad_amount))
    assert r.status_code == 422
    assert client.get("/entries").json() == []


def test_soft_deleted_customer_returns_404(client):
    c = _create_customer(client)
    assert client.delete(f"/customers/{c['id']}").status_code == 204
    r = client.post("/entries", json=_entry_payload(c["id"]))
    assert r.status_code == 404
    assert r.json()["error_code"] == "CUSTOMER_NOT_FOUND"


def test_nonexistent_customer_returns_404(client):
    r = client.post("/entries", json=_entry_payload("no-such-customer"))
    assert r.status_code == 404
    assert r.json()["error_code"] == "CUSTOMER_NOT_FOUND"


@pytest.mark.parametrize(
    "bad_date",
    ["01-11-2025", "2025/11/01", "2025-13-01", "2025-02-30", "2025-1-1", "", "نومبر", "۲۰۲۵-۱۱-۰۱"],
)
def test_invalid_date_rejected(client, bad_date):
    c = _create_customer(client)
    r = client.post("/entries", json=_entry_payload(c["id"], entry_date=bad_date))
    assert r.status_code == 422
    assert r.json()["error_code"] == "INVALID_DATE_FORMAT"


def test_response_amount_is_int(client):
    c = _create_customer(client)
    body = _create_entry(client, c["id"], amount_paisa=12345)
    assert isinstance(body["amount_paisa"], int)
    assert body["amount_paisa"] == 12345
    fetched = client.get(f"/entries/{body['id']}").json()
    assert isinstance(fetched["amount_paisa"], int)


def test_get_entry_by_id(client):
    c = _create_customer(client)
    created = _create_entry(client, c["id"])
    r = client.get(f"/entries/{created['id']}")
    assert r.status_code == 200
    assert r.json()["id"] == created["id"]
    assert r.json()["customer_id"] == c["id"]


def test_get_nonexistent_entry(client):
    r = client.get("/entries/does-not-exist")
    assert r.status_code == 404
    assert r.json()["error_code"] == "ENTRY_NOT_FOUND"


def test_list_entries_filter_by_customer(client):
    a = _create_customer(client, "Ali")
    b = _create_customer(client, "Bilal")
    ea = _create_entry(client, a["id"])
    _create_entry(client, b["id"])
    r = client.get("/entries", params={"customer_id": a["id"]})
    assert r.status_code == 200
    assert [e["id"] for e in r.json()] == [ea["id"]]


def test_list_entries_filter_by_status(client):
    c = _create_customer(client)
    proposed = _create_entry(client, c["id"])
    confirmed = _create_entry(client, c["id"], initial_status="confirmed")
    r = client.get("/entries", params={"status": "confirmed"})
    assert [e["id"] for e in r.json()] == [confirmed["id"]]
    r = client.get("/entries", params={"status": "proposed"})
    assert [e["id"] for e in r.json()] == [proposed["id"]]
    assert len(client.get("/entries").json()) == 2


def test_list_entries_combined_filters(client):
    a = _create_customer(client, "Ali")
    b = _create_customer(client, "Bilal")
    target = _create_entry(client, a["id"], initial_status="confirmed")
    _create_entry(client, a["id"])
    _create_entry(client, b["id"], initial_status="confirmed")
    r = client.get("/entries", params={"customer_id": a["id"], "status": "confirmed"})
    assert [e["id"] for e in r.json()] == [target["id"]]


def test_list_entries_excludes_deleted(client, db):
    from app.models.entry import Entry

    c = _create_customer(client)
    keep = _create_entry(client, c["id"])
    gone = _create_entry(client, c["id"])
    db.query(Entry).filter(Entry.id == gone["id"]).update({"deleted": True})
    db.commit()
    ids = [e["id"] for e in client.get("/entries").json()]
    assert ids == [keep["id"]]
    assert client.get(f"/entries/{gone['id']}").status_code == 404


# --- Edit and soft-delete ---


import json
from datetime import date

from app.models.entry import Entry
from app.services.balance import compute_balance_and_overdue


def _snap(row: AuditRecord, which: str) -> dict:
    return json.loads(getattr(row, f"snapshot_{which}"))


def _patch(client, entry_id: str, **fields):
    return client.patch(f"/entries/{entry_id}", json=fields)


@pytest.mark.parametrize(
    "field,new_value",
    [
        ("amount_paisa", 9999),
        ("entry_type", "jama"),
        ("entry_date", "2025-12-15"),
        ("notes", "corrected note"),
    ],
)
def test_edit_each_permitted_field_audits_before_after(client, db, field, new_value):
    c = _create_customer(client)
    e = _create_entry(client, c["id"], notes="orig")
    r = _patch(client, e["id"], **{field: new_value})
    assert r.status_code == 200, r.text
    assert r.json()[field] == new_value

    audits = _audits(db, e["id"], "entry.update")
    assert len(audits) == 1
    before, after = _snap(audits[0], "before"), _snap(audits[0], "after")
    assert before[field] == e[field]
    assert after[field] == new_value
    # Unchanged fields are identical in both snapshots.
    for key in before:
        if key != field:
            assert before[key] == after[key]


def test_edit_notes_can_be_cleared(client):
    c = _create_customer(client)
    e = _create_entry(client, c["id"], notes="something")
    r = _patch(client, e["id"], notes=None)
    assert r.status_code == 200
    assert r.json()["notes"] is None


@pytest.mark.parametrize("bad_amount", [0, -1, -5000, 100.5, 100.0, "100"])
def test_edit_invalid_amount_rejected_entry_unchanged(client, bad_amount):
    c = _create_customer(client)
    e = _create_entry(client, c["id"])
    r = _patch(client, e["id"], amount_paisa=bad_amount)
    assert r.status_code == 422
    assert client.get(f"/entries/{e['id']}").json()["amount_paisa"] == e["amount_paisa"]


def test_edit_null_amount_rejected(client):
    c = _create_customer(client)
    e = _create_entry(client, c["id"])
    r = _patch(client, e["id"], amount_paisa=None)
    assert r.status_code == 422
    assert client.get(f"/entries/{e['id']}").json()["amount_paisa"] == e["amount_paisa"]


@pytest.mark.parametrize("bad_date", ["01-11-2025", "2025-02-30", "۲۰۲۵-۱۱-۰۱", ""])
def test_edit_invalid_date_rejected(client, bad_date):
    c = _create_customer(client)
    e = _create_entry(client, c["id"])
    r = _patch(client, e["id"], entry_date=bad_date)
    assert r.status_code == 422
    assert r.json()["error_code"] == "INVALID_DATE_FORMAT"
    assert client.get(f"/entries/{e['id']}").json()["entry_date"] == e["entry_date"]


def test_edit_nonexistent_entry(client):
    r = _patch(client, "no-such-entry", amount_paisa=100)
    assert r.status_code == 404
    assert r.json()["error_code"] == "ENTRY_NOT_FOUND"


def test_edit_soft_deleted_entry(client):
    c = _create_customer(client)
    e = _create_entry(client, c["id"])
    assert client.delete(f"/entries/{e['id']}").status_code == 204
    r = _patch(client, e["id"], amount_paisa=100)
    assert r.status_code == 404
    assert r.json()["error_code"] == "ENTRY_NOT_FOUND"


def test_edit_creating_duplicate_confirmed_photo_entry_rejected(client, db):
    c = _create_customer(client)
    a = _create_entry(client, c["id"], amount_paisa=5000)
    b = _create_entry(client, c["id"], amount_paisa=6000)
    # The unique index only covers confirmed entries with a "page:" source.
    db.query(Entry).filter(Entry.id.in_([a["id"], b["id"]])).update(
        {"status": "confirmed", "source": "page:1"}, synchronize_session=False
    )
    db.commit()

    r = _patch(client, b["id"], amount_paisa=5000)
    assert r.status_code == 409
    assert r.json()["error_code"] == "DUPLICATE_ENTRY"
    assert client.get(f"/entries/{b['id']}").json()["amount_paisa"] == 6000
    assert _audits(db, b["id"], "entry.update") == []


def test_soft_delete_entry(client, db):
    c = _create_customer(client)
    keep = _create_entry(client, c["id"], initial_status="confirmed", amount_paisa=1000)
    gone = _create_entry(client, c["id"], initial_status="confirmed", amount_paisa=4000)
    today = date(2025, 12, 1)
    assert compute_balance_and_overdue(c["id"], db, today).balance_paisa == 5000

    assert client.delete(f"/entries/{gone['id']}").status_code == 204

    assert [e["id"] for e in client.get("/entries").json()] == [keep["id"]]
    r = client.get(f"/entries/{gone['id']}")
    assert r.status_code == 404
    assert r.json()["error_code"] == "ENTRY_NOT_FOUND"

    db.expire_all()
    assert compute_balance_and_overdue(c["id"], db, today).balance_paisa == 1000

    audits = _audits(db, gone["id"], "entry.delete")
    assert len(audits) == 1
    assert _snap(audits[0], "before")["deleted"] is False
    assert _snap(audits[0], "after")["deleted"] is True


def test_soft_delete_nonexistent_entry(client):
    r = client.delete("/entries/no-such-entry")
    assert r.status_code == 404
    assert r.json()["error_code"] == "ENTRY_NOT_FOUND"


def test_second_delete_returns_404(client, db):
    c = _create_customer(client)
    e = _create_entry(client, c["id"])
    assert client.delete(f"/entries/{e['id']}").status_code == 204
    r = client.delete(f"/entries/{e['id']}")
    assert r.status_code == 404
    assert r.json()["error_code"] == "ENTRY_NOT_FOUND"
    assert len(_audits(db, e["id"], "entry.delete")) == 1


# --- Confirm and unconfirm ---

_TODAY = date(2025, 12, 1)


def _page_entry(client, customer_id: str, source="page:1", **overrides) -> dict:
    """Create a photo-sourced (``page:`` source) proposed entry via the API."""
    payload = _photo_payload(customer_id, **overrides)
    payload["source"] = source
    r = client.post("/entries", json=payload)
    assert r.status_code == 201, r.text
    return r.json()


def _confirm(client, entry_id: str):
    return client.post(f"/entries/{entry_id}/confirm")


def _unconfirm(client, entry_id: str):
    return client.post(f"/entries/{entry_id}/unconfirm")


def test_confirm_proposed_entry_audits_before_after(client, db):
    c = _create_customer(client)
    e = _create_entry(client, c["id"])
    r = _confirm(client, e["id"])
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "confirmed"

    audits = _audits(db, e["id"], "entry.confirm")
    assert len(audits) == 1
    assert _snap(audits[0], "before")["status"] == "proposed"
    assert _snap(audits[0], "after")["status"] == "confirmed"


def test_confirm_already_confirmed_returns_409(client, db):
    c = _create_customer(client)
    e = _create_entry(client, c["id"], initial_status="confirmed")
    r = _confirm(client, e["id"])
    assert r.status_code == 409
    assert r.json()["error_code"] == "ALREADY_CONFIRMED"
    assert _audits(db, e["id"], "entry.confirm") == []


def test_confirm_photo_duplicate_rejected_entry_stays_proposed(client, db):
    c = _create_customer(client)
    first = _page_entry(client, c["id"])
    second = _page_entry(client, c["id"])
    assert _confirm(client, first["id"]).status_code == 200

    r = _confirm(client, second["id"])
    assert r.status_code == 409
    assert r.json()["error_code"] == "DUPLICATE_ENTRY"
    assert client.get(f"/entries/{second['id']}").json()["status"] == "proposed"
    assert _audits(db, second["id"], "entry.confirm") == []


def test_two_identical_manual_entries_both_confirmable(client):
    c = _create_customer(client)
    a = _create_entry(client, c["id"])
    b = _create_entry(client, c["id"])
    assert _confirm(client, a["id"]).status_code == 200
    assert _confirm(client, b["id"]).status_code == 200
    assert {e["status"] for e in client.get("/entries").json()} == {"confirmed"}


def test_unconfirm_photo_entry_returns_to_proposed_and_updates_balance(client, db):
    c = _create_customer(client)
    e = _page_entry(client, c["id"], amount_paisa=7000)
    assert _confirm(client, e["id"]).status_code == 200
    db.expire_all()
    assert compute_balance_and_overdue(c["id"], db, _TODAY).balance_paisa == 7000

    r = _unconfirm(client, e["id"])
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "proposed"

    db.expire_all()
    assert compute_balance_and_overdue(c["id"], db, _TODAY).balance_paisa == 0
    audits = _audits(db, e["id"], "entry.unconfirm")
    assert len(audits) == 1
    assert _snap(audits[0], "before")["status"] == "confirmed"
    assert _snap(audits[0], "after")["status"] == "proposed"


def test_unconfirm_manual_entry_returns_409(client, db):
    c = _create_customer(client)
    e = _create_entry(client, c["id"], initial_status="confirmed")
    r = _unconfirm(client, e["id"])
    assert r.status_code == 409
    assert r.json()["error_code"] == "MANUAL_UNCONFIRM"
    assert client.get(f"/entries/{e['id']}").json()["status"] == "confirmed"
    assert _audits(db, e["id"], "entry.unconfirm") == []


@pytest.mark.parametrize("photo", [True, False])
def test_unconfirm_already_proposed_returns_409(client, photo):
    c = _create_customer(client)
    e = _page_entry(client, c["id"]) if photo else _create_entry(client, c["id"])
    r = _unconfirm(client, e["id"])
    assert r.status_code == 409
    assert r.json()["error_code"] == "ALREADY_PROPOSED"


@pytest.mark.parametrize("action", [_confirm, _unconfirm])
def test_confirm_unconfirm_nonexistent_entry(client, action):
    r = action(client, "no-such-entry")
    assert r.status_code == 404
    assert r.json()["error_code"] == "ENTRY_NOT_FOUND"


@pytest.mark.parametrize("action", [_confirm, _unconfirm])
def test_confirm_unconfirm_soft_deleted_entry(client, action):
    c = _create_customer(client)
    e = _create_entry(client, c["id"])
    assert client.delete(f"/entries/{e['id']}").status_code == 204
    r = action(client, e["id"])
    assert r.status_code == 404
    assert r.json()["error_code"] == "ENTRY_NOT_FOUND"


def test_reconfirm_after_unconfirm(client, db):
    c = _create_customer(client)
    e = _page_entry(client, c["id"], amount_paisa=3000)
    assert _confirm(client, e["id"]).status_code == 200
    assert _unconfirm(client, e["id"]).status_code == 200
    r = _confirm(client, e["id"])
    assert r.status_code == 200
    assert r.json()["status"] == "confirmed"
    assert len(_audits(db, e["id"], "entry.confirm")) == 2
    db.expire_all()
    assert compute_balance_and_overdue(c["id"], db, _TODAY).balance_paisa == 3000


# --- Integer money ------------------------------------------------------------
# Req 11.1-11.3, 11.5: every money field is a JSON integer, never a float.
import re

_MONEY_KEYS = (
    "amount_paisa",
    "balance_paisa",
    "udhaar_total_paisa",
    "jama_total_paisa",
    "net_change_paisa",
    "total_outstanding_paisa",
)
_BIG = 2**53 + 1  # a float64 cannot represent this exactly


def _is_int(v) -> bool:
    return isinstance(v, int) and not isinstance(v, bool)


def _assert_int_money(obj) -> int:
    """Walk parsed JSON; assert every money field is a true int. Returns count seen."""
    seen = 0
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k in _MONEY_KEYS:
                assert _is_int(v), f"{k}={v!r} is not an int"
                seen += 1
            else:
                seen += _assert_int_money(v)
    elif isinstance(obj, list):
        for item in obj:
            seen += _assert_int_money(item)
    return seen


def _assert_raw_no_decimal(text: str) -> None:
    """Raw JSON text: each money token is a bare integer (no '.', no exponent)."""
    for key in _MONEY_KEYS:
        for m in re.finditer(r'\\?"%s\\?"\s*:\s*([^,}\]\s]+)' % key, text):
            assert re.fullmatch(r"-?[0-9]+", m.group(1)), f"{key} token {m.group(1)!r}"


def _check(response, expected_min: int = 1) -> object:
    assert response.status_code in (200, 201), response.text
    body = response.json()
    assert _assert_int_money(body) >= expected_min
    _assert_raw_no_decimal(response.text)
    return body


@pytest.mark.parametrize("amount", [1, 5000, _BIG, 2**62])
def test_integer_money_across_all_endpoints(client, amount):
    c = _create_customer(client)
    cid = c["id"]

    created = _check(client.post("/entries", json=_entry_payload(cid, amount_paisa=amount)))
    assert created["amount_paisa"] == amount

    eid = created["id"]
    fetched = _check(client.get(f"/entries/{eid}"))
    assert fetched["amount_paisa"] == amount

    # Confirmed manual udhaar so balances / summary have non-zero values.
    confirmed = _check(
        client.post(
            "/entries",
            json=_entry_payload(
                cid, amount_paisa=amount, initial_status="confirmed", notes="confirmed"
            ),
        )
    )
    cid_entry = confirmed["id"]
    listed = _check(client.get("/entries", params={"customer_id": cid}), expected_min=2)
    assert {e["amount_paisa"] for e in listed} == {amount}

    patched = _check(client.patch(f"/entries/{eid}", json={"amount_paisa": amount + 1}))
    assert patched["amount_paisa"] == amount + 1

    bal = _check(client.get(f"/balances/{cid}"))
    assert bal["balance_paisa"] == amount
    bals = _check(client.get("/balances"))
    assert bals[0]["balance_paisa"] == amount

    summ = _check(client.get("/summary", params={"year": 2025, "month": 11}), expected_min=4)
    assert summ["udhaar_total_paisa"] == amount
    assert summ["jama_total_paisa"] == 0
    assert summ["net_change_paisa"] == amount
    assert summ["total_outstanding_paisa"] == amount
    summ_c = _check(
        client.get("/summary", params={"year": 2025, "month": 11, "customer_id": cid}),
        expected_min=4,
    )
    assert summ_c["net_change_paisa"] == amount

    # Audit trails: snapshots are JSON strings; money inside must be ints too.
    trail = _check(client.get(f"/entries/{eid}/audit"), expected_min=0)
    assert [r["action_type"] for r in trail] == ["entry.create", "entry.update"]
    seen = 0
    for rec in trail:
        _assert_raw_no_decimal(rec["snapshot_after"])
        seen += _assert_int_money(json.loads(rec["snapshot_after"]))
        if rec["snapshot_before"] is not None:
            _assert_raw_no_decimal(rec["snapshot_before"])
            seen += _assert_int_money(json.loads(rec["snapshot_before"]))
    assert seen == 3  # create(after) + update(before, after)
    confirmed_trail = client.get(f"/entries/{cid_entry}/audit").json()
    assert json.loads(confirmed_trail[0]["snapshot_after"])["amount_paisa"] == amount


def test_integer_money_jama_and_advance(client):
    cid = _create_customer(client)["id"]
    _create_entry(client, cid, amount_paisa=_BIG, initial_status="confirmed")
    _create_entry(
        client, cid, amount_paisa=_BIG + 2, entry_type="jama", initial_status="confirmed"
    )
    bal = _check(client.get(f"/balances/{cid}"))
    assert bal["balance_paisa"] == -2 and bal["is_advance"] is True
    summ = _check(client.get("/summary", params={"year": 2025, "month": 11}), expected_min=4)
    assert summ["jama_total_paisa"] == _BIG + 2
    assert summ["net_change_paisa"] == -2


@pytest.mark.parametrize(
    "raw", ["100.5", "100.0", "1e2", "1E2", "1.0e2", '"100"', "true", "0", "-5"]
)
def test_non_integer_money_rejected_on_create(client, raw):
    cid = _create_customer(client)["id"]
    body = (
        '{"customer_id": "%s", "amount_paisa": %s, "entry_type": "udhaar", '
        '"entry_date": "2025-11-01", "source": "manual"}' % (cid, raw)
    )
    r = client.post("/entries", content=body, headers={"Content-Type": "application/json"})
    assert r.status_code == 422, r.text
    assert client.get("/entries").json() == []


@pytest.mark.parametrize("raw", ["100.5", "100.0", "1e2"])
def test_float_money_rejected_on_patch(client, raw):
    cid = _create_customer(client)["id"]
    e = _create_entry(client, cid, amount_paisa=700)
    r = client.patch(
        f"/entries/{e['id']}",
        content='{"amount_paisa": %s}' % raw,
        headers={"Content-Type": "application/json"},
    )
    assert r.status_code == 422, r.text
    assert client.get(f"/entries/{e['id']}").json()["amount_paisa"] == 700
