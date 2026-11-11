"""Tests for queries/answer_builder (reminders-and-voice 11.13)."""
from datetime import date

import pytest

from app.models.customer import Customer
from app.models.entry import Entry
from app.queries.answer_builder import build_answer
from app.queries.intent import Intent
from app.services.balance import compute_balance_and_overdue

TODAY = date(2026, 11, 30)


def _cust(db, name, deleted=False):
    c = Customer(name=name, deleted=deleted)
    db.add(c)
    db.commit()
    return c.id


def _entry(db, cid, kind, amount, d):
    db.add(Entry(customer_id=cid, entry_type=kind, amount_paisa=amount, entry_date=d,
                 status="confirmed", deleted=False, source="manual", notes=None))
    db.commit()


def _ask(db, intent, lang="english", customer_id=None):
    return build_answer(db, intent, "fallback", lang, TODAY, customer_id)


def test_exact_match_figures_equal_ledger(db):
    cid = _cust(db, "Ahmed")
    _entry(db, cid, "udhaar", 125000, "2026-10-03")
    a = _ask(db, Intent.balance("Ahmed"))
    rec = compute_balance_and_overdue(cid, db, TODAY)
    assert a.match_status == "exact"
    assert (a.customer_id, a.balance_paisa, a.days_overdue, a.oldest_unpaid_date, a.is_advance) == (
        cid, rec.balance_paisa, rec.days_overdue, rec.oldest_unpaid_date, False)
    assert "Rs. 1,250" in a.answer_text and "3 October 2026" in a.answer_text
    assert a.direction == "ltr" and a.message_ur and "باقی" in a.message_ur


def test_urdu_has_rtl_and_no_message_ur(db):
    cid = _cust(db, "Ahmed")
    _entry(db, cid, "udhaar", 100, "2026-10-03")
    a = _ask(db, Intent.balance("Ahmed"), "urdu")
    assert a.direction == "rtl" and a.message_ur is None


def test_zero_balance_and_advance(db):
    z = _cust(db, "Zara")
    _entry(db, z, "udhaar", 500, "2026-10-01")
    _entry(db, z, "jama", 500, "2026-10-02")
    a = _ask(db, Intent.balance("Zara"))
    assert a.balance_paisa == 0 and "nothing due" in a.answer_text

    b = _cust(db, "Bilal")
    _entry(db, b, "jama", 25050, "2026-10-02")
    a = _ask(db, Intent.balance("Bilal"))
    assert a.is_advance is True and a.balance_paisa == -25050
    assert "advance" in a.answer_text and "Rs. 250.50" in a.answer_text
    assert "-" not in a.answer_text.split("Rs.")[1]


def test_non_exact_statuses_return_no_figures(db):
    _cust(db, "Ahmed Khan")
    _cust(db, "Ahmed Khanum")
    a = _ask(db, Intent.balance("Ahmed Khan x"))
    assert a.match_status in ("probable", "ambiguous")
    assert a.balance_paisa is None and a.customer_id is None
    assert 1 <= len(a.candidates) <= 5

    n = _ask(db, Intent.balance("Zzzzqqq"))
    assert n.match_status == "none" and n.candidates == [] and n.balance_paisa is None
    assert db.query(Customer).count() == 2


def test_customer_id_shortcut_and_unknown(db):
    cid = _cust(db, "Ahmed Khan")
    _cust(db, "Ahmed Khanum")
    _entry(db, cid, "udhaar", 700, "2026-11-01")
    a = _ask(db, Intent.balance("ahmed"), customer_id=cid)
    assert a.match_status == "exact" and a.candidates == [] and a.balance_paisa == 700
    with pytest.raises(LookupError):
        _ask(db, Intent.balance("ahmed"), customer_id="nope")
    gone = _cust(db, "Gone", deleted=True)
    with pytest.raises(LookupError):
        _ask(db, Intent.balance("gone"), customer_id=gone)


def test_customer_id_ignored_for_other_intents(db):
    cid = _cust(db, "Ali")
    _entry(db, cid, "udhaar", 900, "2026-11-01")
    a = _ask(db, Intent("total_outstanding"), customer_id="nope")
    assert a.total_outstanding_paisa == 900 and a.customer_id is None


def test_total_outstanding(db):
    a = _ask(db, Intent("total_outstanding"))
    assert a.total_outstanding_paisa == 0 and a.customer_count == 0 and a.match_status is None
    x, y, z = _cust(db, "X"), _cust(db, "Y"), _cust(db, "Z")
    _entry(db, x, "udhaar", 1000, "2026-11-01")
    _entry(db, y, "udhaar", 2500, "2026-11-01")
    _entry(db, z, "jama", 300, "2026-11-01")  # advance, excluded
    a = _ask(db, Intent("total_outstanding"))
    assert (a.total_outstanding_paisa, a.customer_count) == (3500, 2)
    assert "Rs. 35" in a.answer_text


def test_top_overdue_empty_cap_and_order(db):
    a = _ask(db, Intent("top_overdue"))
    assert a.items == [] and "Nothing is overdue" in a.answer_text

    ids = []
    for i in range(7):
        cid = _cust(db, f"C{i}")
        ids.append(cid)
        _entry(db, cid, "udhaar", 100 * (i + 1), "2026-10-01")
    old = _cust(db, "Old")
    _entry(db, old, "udhaar", 50, "2026-01-01")
    a = _ask(db, Intent("top_overdue"))
    assert len(a.items) == 5
    assert a.items[0].customer_id == old
    # equal days_overdue: balance descending
    assert [i.balance_paisa for i in a.items[1:]] == [700, 600, 500, 400]
    assert a.answer_text.startswith("Oldest debts:")


def test_unknown_has_no_figures(db):
    a = _ask(db, Intent("unknown"), "roman_urdu")
    assert a.match_status is None and a.balance_paisa is None and a.items == []
    assert a.answer_text.count('"') == 6
    assert a.parser_used == "fallback" and a.intent.kind == "unknown"
