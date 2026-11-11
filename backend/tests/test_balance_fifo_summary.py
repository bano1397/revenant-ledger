"""Tests for fifo_summary and bulk_balance_views (reminders-and-voice 1.4)."""
from datetime import date

from sqlalchemy import event

from app.models.customer import Customer
from app.models.entry import Entry
from app.services.balance import (
    bulk_balance_views,
    compute_balance_and_overdue,
    fifo_summary,
)

TODAY = date(2025, 11, 30)


def _add(db, cid, entry_type, amount, entry_date, **kw):
    e = Entry(
        customer_id=cid, entry_type=entry_type, amount_paisa=amount,
        entry_date=entry_date, status=kw.pop("status", "confirmed"),
        deleted=kw.pop("deleted", False), source=kw.pop("source", "manual"),
        notes=kw.pop("notes", None),
    )
    db.add(e)
    db.commit()
    return e


def _cust(db, name="Ali", deleted=False):
    c = Customer(name=name, deleted=deleted)
    db.add(c)
    db.commit()
    return c.id


def _confirmed(db, cid):
    return (
        db.query(Entry)
        .filter(Entry.customer_id == cid, Entry.status == "confirmed",
                Entry.deleted.is_(False))
        .all()
    )


def _check_equal(db, cid):
    s = fifo_summary(_confirmed(db, cid))
    r = compute_balance_and_overdue(cid, db, TODAY)
    assert s.balance_paisa == r.balance_paisa
    oldest = s.oldest_unpaid.entry_date if s.oldest_unpaid else None
    assert oldest == r.oldest_unpaid_date
    return s, r


def test_no_entries(db):
    s, _ = _check_equal(db, _cust(db))
    assert s.balance_paisa == 0 and s.oldest_unpaid is None


def test_only_jama(db):
    cid = _cust(db)
    _add(db, cid, "jama", 500, "2025-11-01")
    s, r = _check_equal(db, cid)
    assert s.oldest_unpaid is None and r.is_advance


def test_fully_paid(db):
    cid = _cust(db)
    _add(db, cid, "udhaar", 500, "2025-11-01")
    _add(db, cid, "jama", 500, "2025-11-02")
    s, _ = _check_equal(db, cid)
    assert s.balance_paisa == 0 and s.oldest_unpaid is None


def test_partly_paid(db):
    cid = _cust(db)
    _add(db, cid, "udhaar", 500, "2025-11-01")
    u2 = _add(db, cid, "udhaar", 300, "2025-11-10")
    _add(db, cid, "jama", 600, "2025-11-12")
    s, r = _check_equal(db, cid)
    assert s.oldest_unpaid.id == u2.id
    assert r.days_overdue == 20


def test_ties_on_date(db):
    cid = _cust(db)
    _add(db, cid, "udhaar", 100, "2025-11-01", source="b")
    big = _add(db, cid, "udhaar", 900, "2025-11-01", source="a")
    s, _ = _check_equal(db, cid)
    assert s.oldest_unpaid.id == big.id


def test_bulk_matches_per_customer_and_constant_queries(db):
    ids = []
    for i in range(30):
        cid = _cust(db, f"C{i}")
        ids.append(cid)
        _add(db, cid, "udhaar", 100 + i, f"2025-10-{1 + i % 28:02d}")
        if i % 3 == 0:
            _add(db, cid, "jama", 50, "2025-11-01")
        if i % 5 == 0:
            _add(db, cid, "udhaar", 70, "2025-11-02", deleted=True)
    _cust(db, "Gone", deleted=True)

    statements = []

    def _count(*args, **kwargs):
        statements.append(1)

    bind = db.get_bind()
    event.listen(bind, "before_cursor_execute", _count)
    try:
        views = bulk_balance_views(db, TODAY)
    finally:
        event.remove(bind, "before_cursor_execute", _count)
    assert len(statements) == 2
    assert {v.customer.id for v in views} == set(ids)
    for v in views:
        assert v.record == compute_balance_and_overdue(v.customer.id, db, TODAY)
