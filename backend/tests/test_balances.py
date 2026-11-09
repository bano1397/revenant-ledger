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
