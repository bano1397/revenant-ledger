"""PBT-RV-1: drafted messages carry the exact amount, date and name."""
from __future__ import annotations

from datetime import date

from hypothesis import given
from hypothesis import strategies as st

from app.reminders.display_date import format_display_date, parse_display_date
from app.reminders.message_builder import build_message
from app.reminders.rupee_text import format_rupees, parse_rupees
from tests.strategies_reminders import customer_names, iso_dates, paisa

_ASCII_DIGITS = set("0123456789")


# Feature: reminders-and-voice, Property 1: Drafted messages carry the exact amount, date and name
# (PBT-RV-1)
# **Validates: Requirements 3.7, 3.8, 3.9, 3.15, 6.4, 6.5, 6.6, 6.7, 11.5**
@given(amount=paisa())
def test_rupee_text_round_trip(amount: int) -> None:
    assert parse_rupees(format_rupees(amount)) == amount


@given(
    balance=st.integers(min_value=1, max_value=99_999_999_999),
    iso=iso_dates(),
    name=customer_names(),
    language=st.sampled_from(["urdu", "roman_urdu"]),
)
def test_message_contains_amount_date_and_name(balance, iso, name, language) -> None:
    msg = build_message(
        language,
        customer_name=name,
        amount_paisa=balance,
        oldest_unpaid_date=iso,
        shop_name=None,
        include_proof_sentence=False,
    )
    rupees = format_rupees(balance)
    display = format_display_date(date.fromisoformat(iso), language)

    assert rupees in msg.text
    assert display in msg.text
    assert name in msg.text  # character for character (isolates only wrap it)

    # ASCII digits only in the amount and the date.
    for value in (rupees, display):
        assert all(not ch.isdigit() or ch in _ASCII_DIGITS for ch in value)

    # Display_Date round trip.
    assert parse_display_date(display, language) == date.fromisoformat(iso)
