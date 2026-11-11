"""Tests for ReminderRepository."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import event

from app.models import Customer, Entry, Reminder
from app.reminders.repository import ReminderRepository

T0 = datetime(2026, 10, 1, 12, 0, tzinfo=timezone.utc)


@pytest.fixture()
def repo(db):
    return ReminderRepository(db)


def _customer(db, name="Ahmed"):
    c = Customer(name=name)
    db.add(c)
    db.flush()
    e = Entry(
        customer_id=c.id, amount_paisa=1000, entry_type="udhaar",
        entry_date="2026-09-01", source="manual", status="confirmed",
    )
    db.add(e)
    db.flush()
    return c, e


def _reminder(db, c, e, status="draft", created=T0, rid=None, approved=None):
    data = dict(
        customer_id=c.id, language="urdu", message_text="hi", balance_paisa=1000,
        oldest_unpaid_date="2026-09-01", days_overdue=3,
        oldest_unpaid_entry_id=e.id, proof_source="manual", status=status,
        created_at=created,
    )
    if rid:
        data["id"] = rid
    if status == "approved":
        data["share_link"] = "https://wa.me/?text=hi"
        data["approved_at"] = approved or created
    r = Reminder(**data)
    db.add(r)
    db.flush()
    return r


def test_settings_upsert_and_get(db, repo):
    c, _ = _customer(db)
    assert repo.get_settings(c.id) is None
    repo.upsert_settings(c.id, False, "923001234567")
    assert repo.get_settings(c.id).phone == "923001234567"
    repo.upsert_settings(c.id, True, None)
    s = repo.get_settings(c.id)
    assert s.do_not_remind is True and s.phone is None


def test_settings_by_customer(db, repo):
    a, _ = _customer(db, "A")
    b, _ = _customer(db, "B")
    repo.upsert_settings(a.id, True, None)
    got = repo.settings_by_customer([a.id, b.id])
    assert set(got) == {a.id}
    assert repo.settings_by_customer([]) == {}


def test_open_drafts(db, repo):
    c, e = _customer(db)
    assert repo.open_draft_for(c.id) is None
    _reminder(db, c, e, status="discarded")
    d = _reminder(db, c, e, status="draft")
    assert repo.open_draft_for(c.id).id == d.id
    assert [r.id for r in repo.open_drafts_for(c.id)] == [d.id]


def test_open_draft_ids_and_last_approved_single_query(db, repo):
    custs = [_customer(db, f"C{i}") for i in range(5)]
    for i, (c, e) in enumerate(custs):
        _reminder(db, c, e, status="approved", approved=T0 + timedelta(days=i))
        _reminder(db, c, e, status="approved", approved=T0 + timedelta(days=i + 10))
    c0, e0 = custs[0]
    d = _reminder(db, c0, e0, status="draft")
    ids = [c.id for c, _ in custs]
    db.commit()

    count = {"n": 0}

    def _count(*_a, **_k):
        count["n"] += 1

    event.listen(db.get_bind(), "before_cursor_execute", _count)
    try:
        drafts = repo.open_draft_ids(ids)
        approved = repo.last_approved_at(ids)
    finally:
        event.remove(db.get_bind(), "before_cursor_execute", _count)
    assert count["n"] == 2
    assert drafts == {c0.id: d.id}
    assert set(approved) == set(ids)
    assert approved[custs[2][0].id].replace(tzinfo=None) == (
        T0 + timedelta(days=12)
    ).replace(tzinfo=None)
    assert repo.open_draft_ids([]) == {} and repo.last_approved_at([]) == {}


def test_list_filters_ordering_and_total(db, repo):
    c1, e1 = _customer(db, "A")
    c2, e2 = _customer(db, "B")
    r_a = _reminder(db, c1, e1, status="discarded", created=T0, rid="aaa")
    r_b = _reminder(db, c1, e1, status="approved", created=T0, rid="bbb")  # same ts
    r_c = _reminder(db, c2, e2, status="draft", created=T0 + timedelta(hours=1), rid="ccc")
    items, total = repo.list(None, None, 50, 0)
    assert [r.id for r in items] == [r_c.id, r_b.id, r_a.id] and total == 3
    items, total = repo.list("approved", None, 50, 0)
    assert [r.id for r in items] == [r_b.id] and total == 1
    items, total = repo.list(None, c1.id, 50, 0)
    assert [r.id for r in items] == [r_b.id, r_a.id] and total == 2
    items, total = repo.list(None, None, 1, 1)
    assert [r.id for r in items] == [r_b.id] and total == 3


def test_approve_if_draft(db, repo):
    c, e = _customer(db)
    r = _reminder(db, c, e)
    assert repo.approve_if_draft(r.id, T0, "https://wa.me/?text=x") is True
    db.expire_all()
    got = repo.get(r.id)
    assert got.status == "approved" and got.share_link == "https://wa.me/?text=x"
    assert repo.approve_if_draft(r.id, T0, "other") is False
    assert repo.get(r.id).share_link == "https://wa.me/?text=x"


def test_approve_if_draft_false_for_non_draft_and_missing(db, repo):
    c, e = _customer(db)
    r = _reminder(db, c, e, status="discarded")
    assert repo.approve_if_draft(r.id, T0, "x") is False
    assert repo.approve_if_draft("missing", T0, "x") is False
    assert repo.get(r.id).status == "discarded"
