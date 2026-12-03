"""Unit tests for compute_balance_and_overdue (FIFO edge cases). Req 7.3-7.6."""
from datetime import date

from app.models.customer import Customer
from app.models.entry import Entry
from app.services.balance import _sort_key, compute_balance_and_overdue

TODAY = date(2025, 11, 30)


def _customer(db) -> str:
    c = Customer(name="Ali")
    db.add(c)
    db.commit()
    return c.id


def _add(db, cid, entry_type, amount, entry_date, *, status="confirmed",
         deleted=False, notes=None, source="manual"):
    e = Entry(
        customer_id=cid, entry_type=entry_type, amount_paisa=amount,
        entry_date=entry_date, status=status, deleted=deleted,
        notes=notes, source=source,
    )
    db.add(e)
    db.commit()
    return e


# ---------------------------------------------------------------- FIFO edge cases


def test_no_entries(db):
    cid = _customer(db)
    r = compute_balance_and_overdue(cid, db, TODAY)
    assert r.balance_paisa == 0
    assert r.days_overdue == 0
    assert r.is_advance is False
    assert r.oldest_unpaid_date is None


def test_only_udhaar_oldest_is_first_date(db):
    cid = _customer(db)
    _add(db, cid, "udhaar", 500, "2025-11-10")
    _add(db, cid, "udhaar", 300, "2025-11-01")
    _add(db, cid, "udhaar", 200, "2025-11-20")
    r = compute_balance_and_overdue(cid, db, TODAY)
    assert r.balance_paisa == 1000
    assert r.oldest_unpaid_date == "2025-11-01"
    assert r.days_overdue == 29
    assert r.is_advance is False


def test_jama_exceeds_udhaar_is_advance(db):
    cid = _customer(db)
    _add(db, cid, "udhaar", 500, "2025-11-01")
    _add(db, cid, "jama", 800, "2025-11-05")
    r = compute_balance_and_overdue(cid, db, TODAY)
    assert r.balance_paisa == -300
    assert r.is_advance is True
    assert r.days_overdue == 0
    assert r.oldest_unpaid_date is None


def test_exact_coverage(db):
    cid = _customer(db)
    _add(db, cid, "udhaar", 500, "2025-11-01")
    _add(db, cid, "udhaar", 300, "2025-11-02")
    _add(db, cid, "jama", 800, "2025-11-05")
    r = compute_balance_and_overdue(cid, db, TODAY)
    assert r.balance_paisa == 0
    assert r.is_advance is False
    assert r.days_overdue == 0
    assert r.oldest_unpaid_date is None


def test_partial_coverage_sets_oldest_unpaid(db):
    cid = _customer(db)
    _add(db, cid, "udhaar", 500, "2025-11-01")  # fully covered
    _add(db, cid, "udhaar", 300, "2025-11-10")  # partially covered
    _add(db, cid, "udhaar", 200, "2025-11-20")  # untouched
    _add(db, cid, "jama", 600, "2025-11-25")
    r = compute_balance_and_overdue(cid, db, TODAY)
    assert r.balance_paisa == 400
    assert r.oldest_unpaid_date == "2025-11-10"
    assert r.days_overdue == 20


def test_partial_coverage_of_first_udhaar(db):
    cid = _customer(db)
    _add(db, cid, "udhaar", 500, "2025-11-01")
    _add(db, cid, "jama", 100, "2025-11-02")
    r = compute_balance_and_overdue(cid, db, TODAY)
    assert r.oldest_unpaid_date == "2025-11-01"
    assert r.balance_paisa == 400


# ---------------------------------------------------------------- tiebreaker


def test_sort_key_tiebreaker_order():
    def mk(amount, notes, source):
        return Entry(entry_date="2025-11-01", amount_paisa=amount,
                     notes=notes, source=source, entry_type="udhaar")

    a = mk(300, "b", "manual")
    b = mk(300, "a", "page:2:row1")
    c = mk(300, "a", "page:1:row1")
    d = mk(900, "z", "manual")      # larger amount first
    e = mk(300, None, "manual")     # NULL notes last among equals
    ordered = sorted([a, b, c, d, e], key=_sort_key)
    assert ordered == [d, c, b, a, e]


def test_same_date_entries_deterministic_regardless_of_insert_order(db):
    cid = _customer(db)
    specs = [
        (300, "b", "manual"),
        (300, "a", "page:2:row1"),
        (900, "z", "manual"),
        (300, None, "manual"),
    ]
    for amount, notes, source in specs:
        _add(db, cid, "udhaar", amount, "2025-11-01", notes=notes, source=source)
    # Jama of 900 fully covers the largest (900) first, leaving the 300s unpaid.
    _add(db, cid, "jama", 900, "2025-11-02")
    first = compute_balance_and_overdue(cid, db, TODAY)

    # Same data inserted in reverse order for another customer.
    cid2 = _customer(db)
    for amount, notes, source in reversed(specs):
        _add(db, cid2, "udhaar", amount, "2025-11-01", notes=notes, source=source)
    _add(db, cid2, "jama", 900, "2025-11-02")
    second = compute_balance_and_overdue(cid2, db, TODAY)

    assert first.balance_paisa == second.balance_paisa == 900
    assert first.oldest_unpaid_date == second.oldest_unpaid_date == "2025-11-01"
    assert first.days_overdue == second.days_overdue == 29


# ---------------------------------------------------------------- exclusions


def test_proposed_entries_excluded(db):
    cid = _customer(db)
    _add(db, cid, "udhaar", 500, "2025-11-10")
    _add(db, cid, "udhaar", 700, "2025-11-01", status="proposed")
    _add(db, cid, "jama", 100, "2025-11-12", status="proposed")
    r = compute_balance_and_overdue(cid, db, TODAY)
    assert r.balance_paisa == 500
    assert r.oldest_unpaid_date == "2025-11-10"


def test_soft_deleted_entries_excluded(db):
    cid = _customer(db)
    _add(db, cid, "udhaar", 500, "2025-11-10")
    _add(db, cid, "udhaar", 700, "2025-11-01", deleted=True)
    _add(db, cid, "jama", 100, "2025-11-12", deleted=True)
    r = compute_balance_and_overdue(cid, db, TODAY)
    assert r.balance_paisa == 500
    assert r.oldest_unpaid_date == "2025-11-10"


def test_other_customers_entries_excluded(db):
    cid = _customer(db)
    other = _customer(db)
    _add(db, other, "udhaar", 999, "2025-11-01")
    r = compute_balance_and_overdue(cid, db, TODAY)
    assert r.balance_paisa == 0


# --- Balance endpoints ---
# Req 4.2, 7. Dates are relative to get_today() because the endpoints use it.

from datetime import timedelta

from app.dependencies import get_today


def _named_customer(db, name, deleted=False) -> str:
    c = Customer(name=name, deleted=deleted)
    db.add(c)
    db.commit()
    return c.id


def _ago(days: int) -> str:
    return (get_today() - timedelta(days=days)).isoformat()


def test_endpoint_excludes_proposed_entries(client, db):
    cid = _named_customer(db, "Ali")
    _add(db, cid, "udhaar", 500, _ago(10))
    _add(db, cid, "udhaar", 900, _ago(20), status="proposed")
    _add(db, cid, "jama", 200, _ago(5), status="proposed")
    body = client.get(f"/balances/{cid}").json()
    assert body["balance_paisa"] == 500
    assert body["days_overdue"] == 10


def test_endpoint_advance_customer(client, db):
    cid = _named_customer(db, "Bilal")
    _add(db, cid, "udhaar", 300, _ago(10))
    _add(db, cid, "jama", 800, _ago(5))
    body = client.get(f"/balances/{cid}").json()
    assert body["balance_paisa"] == -500
    assert body["days_overdue"] == 0
    assert body["is_advance"] is True


def test_endpoint_days_overdue_from_oldest_unpaid_udhaar(client, db):
    cid = _named_customer(db, "Chand")
    _add(db, cid, "udhaar", 500, _ago(40))  # fully paid
    _add(db, cid, "udhaar", 300, _ago(15))  # oldest unpaid
    _add(db, cid, "udhaar", 200, _ago(3))
    _add(db, cid, "jama", 500, _ago(30))
    body = client.get(f"/balances/{cid}").json()
    assert body["balance_paisa"] == 500
    assert body["days_overdue"] == 15
    assert body["oldest_unpaid_date"] == _ago(15)


def test_endpoint_zero_balance_customer(client, db):
    cid = _named_customer(db, "Danish")
    _add(db, cid, "udhaar", 500, _ago(10))
    _add(db, cid, "jama", 500, _ago(2))
    body = client.get(f"/balances/{cid}").json()
    assert body["balance_paisa"] == 0
    assert body["days_overdue"] == 0
    assert body["is_advance"] is False


def test_list_sorted_by_days_overdue_desc_and_excludes_deleted(client, db):
    old = _named_customer(db, "Old")
    newer = _named_customer(db, "Newer")
    adv = _named_customer(db, "Advance")
    zero = _named_customer(db, "Zero")
    gone = _named_customer(db, "Gone", deleted=True)
    _add(db, newer, "udhaar", 100, _ago(5))
    _add(db, old, "udhaar", 100, _ago(50))
    _add(db, adv, "udhaar", 100, _ago(30))
    _add(db, adv, "jama", 300, _ago(1))
    _add(db, gone, "udhaar", 100, _ago(90))
    resp = client.get("/balances")
    assert resp.status_code == 200
    rows = resp.json()
    ids = [r["customer_id"] for r in rows]
    assert gone not in ids
    assert ids[:2] == [old, newer]
    assert set(ids[2:]) == {adv, zero}
    assert [r["days_overdue"] for r in rows] == [50, 5, 0, 0]


def test_balance_unknown_customer_404(client):
    resp = client.get("/balances/does-not-exist")
    assert resp.status_code == 404
    assert "CUSTOMER_NOT_FOUND" in resp.text


def test_balance_soft_deleted_customer_404(client, db):
    cid = _named_customer(db, "Gone", deleted=True)
    resp = client.get(f"/balances/{cid}")
    assert resp.status_code == 404
    assert "CUSTOMER_NOT_FOUND" in resp.text


def test_balance_paisa_is_json_integer(client, db):
    cid = _named_customer(db, "Eman")
    _add(db, cid, "udhaar", 12345, _ago(1))
    single = client.get(f"/balances/{cid}").json()
    listed = client.get("/balances").json()[0]
    for body in (single, listed):
        assert type(body["balance_paisa"]) is int
        assert body["balance_paisa"] == 12345
