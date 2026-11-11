"""The shared strategies respect their documented bounds."""
from __future__ import annotations

from datetime import date

from hypothesis import given

from app.reminders import ReminderLanguage
from tests import strategies_reminders as s


def test_reminder_language_values():
    assert set(ReminderLanguage.__args__) == {"urdu", "roman_urdu"}


@given(s.customer_names())
def test_customer_names_bounds(name):
    assert 1 <= len(name) <= 100
    assert name.strip()


@given(s.shop_names())
def test_shop_names_bounds(name):
    assert 1 <= len(name) <= 100
    assert name == name.strip()


@given(s.iso_dates())
def test_iso_dates_in_range(text):
    d = date.fromisoformat(text)
    assert date(1000, 1, 1) <= d <= date(9999, 12, 31)


@given(s.paisa())
def test_paisa_bounds(x):
    assert isinstance(x, int)
    assert 0 <= x <= 99_999_999_999


@given(s.phones())
def test_phones_are_strings(p):
    assert isinstance(p, str)


@given(s.message_texts())
def test_message_texts_bounds(text):
    assert 1 <= len(text) <= 1000
    text.encode("utf-8")  # no lone surrogates
