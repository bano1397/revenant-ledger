"""Tests for the reminder candidate service."""
from __future__ import annotations

from datetime import date, datetime, timezone

from app.dependencies import Pagination
from app.models import Customer, Entry, Reminder, ReminderSettings
from app.reminders.candidate_service import list_candidates
from tests.helpers.pages import make_page_with_row

TODAY = date(2026, 10, 10)
ALL = Pagination(limit=200, offset=0)


def _cust(db, name, deleted=False):
    c = Customer(name=name, deleted=deleted)
    db.add(c)
    db.flush()
    return c


def _entry(db, c, amount, kind="udhaar", day="2026-09-01", source="manual"):
    e = Entry(
        customer_id=c.id, amount_paisa=amount, entry_type=kind,
        entry_date=day, source=source, status="confirmed",
    )
    db.add(e)
    db.commit()
    return e


def _names(res):
    return [i.customer_name for i in res.items]


def test_exclusions(db, image_store):
    pos = _cust(db, "Pos"); _entry(db, pos, 1000)
    zero = _cust(db, "Zero"); _entry(db, zero, 1000); _entry(db, zero, 1000, "jama")
    adv = _cust(db, "Adv"); _entry(db, adv, 500, "jama")
    gone = _cust(db, "Gone", deleted=True); _entry(db, gone, 1000)
    dnr = _cust(db, "Dnr"); _entry(db, dnr, 1000)
    db.add(ReminderSettings(customer_id=dnr.id, do_not_remind=True))
    db.commit()
    res = list_candidates(db, image_store, TODAY, ALL)
    assert _names(res) == ["Pos"]
    assert res.total == 1


def test_ordering_with_ties(db, image_store):
    for name, day in [("B", "2026-09-01"), ("A", "2026-09-01"), ("Old", "2026-08-01"), ("New", "2026-10-01")]:
        _entry(db, _cust(db, name), 100, day=day)
    res = list_candidates(db, image_store, TODAY, ALL)
    assert _names(res) == ["Old", "A", "B", "New"]
    assert [i.days_overdue for i in res.items] == [70, 39, 39, 9]


def test_future_dated_debt_has_zero_days(db, image_store):
    _entry(db, _cust(db, "F"), 100, day="2026-12-01")
    res = list_candidates(db, image_store, TODAY, ALL)
    assert res.items[0].days_overdue == 0


def test_fields_and_proof(db, image_store):
    page = make_page_with_row(db, image_store)
    a = _cust(db, "Ahmed"); _entry(db, a, 125000, source=page.source)
    m = _cust(db, "Manual"); _entry(db, m, 100, day="2026-09-05")
    db.add(ReminderSettings(customer_id=a.id, do_not_remind=False, phone="923001234567"))
    approved = datetime(2026, 10, 2, tzinfo=timezone.utc)
    e = db.query(Entry).filter_by(customer_id=a.id).one()
    kw = dict(customer_id=a.id, language="urdu", message_text="x", balance_paisa=125000,
              oldest_unpaid_date="2026-09-01", days_overdue=9,
              oldest_unpaid_entry_id=e.id, proof_source=page.source)
    db.add(Reminder(status="approved", approved_at=approved, share_link="https://wa.me/?text=x", **kw))
    db.flush()
    db.add(Reminder(status="draft", **kw))
    db.commit()
    res = {i.customer_name: i for i in list_candidates(db, image_store, TODAY, ALL).items}
    ah = res["Ahmed"]
    assert ah.balance_paisa == 125000 and ah.oldest_unpaid_date == "2026-09-01"
    assert ah.has_phone and ah.proof_available and ah.do_not_remind is False
    assert ah.last_approved_at is not None and ah.open_draft_id is not None
    mn = res["Manual"]
    assert not mn.has_phone and not mn.proof_available
    assert mn.last_approved_at is None and mn.open_draft_id is None


def test_missing_image_means_no_proof(db, image_store):
    page = make_page_with_row(db, image_store, store_image=False)
    _entry(db, _cust(db, "X"), 100, source=page.source)
    assert list_candidates(db, image_store, TODAY, ALL).items[0].proof_available is False


def test_balance_change_visible_next_call(db, image_store):
    c = _cust(db, "C"); _entry(db, c, 1000)
    assert list_candidates(db, image_store, TODAY, ALL).total == 1
    _entry(db, c, 1000, "jama")
    assert list_candidates(db, image_store, TODAY, ALL).total == 0


def test_pagination_total_before_slice(db, image_store):
    for n in "ABCDE":
        _entry(db, _cust(db, n), 100)
    res = list_candidates(db, image_store, TODAY, Pagination(limit=2, offset=1))
    assert res.total == 5 and _names(res) == ["B", "C"]
    assert (res.limit, res.offset) == (2, 1)
    assert list_candidates(db, image_store, TODAY, Pagination(limit=2, offset=10)).items == []


def test_empty_ledger(db, image_store):
    res = list_candidates(db, image_store, TODAY, ALL)
    assert res.items == [] and res.total == 0
