"""Property test for the Share_Link round trip.
# Feature: reminders-and-voice, Property 3: Share_Link round trip
# PBT-RV-3
**Validates: Requirements 5.11, 5.12, 5.22, 11.7**
"""
from __future__ import annotations

from urllib.parse import parse_qs, urlsplit

from hypothesis import given, strategies as st

from app.reminders.phone import normalise_phone
from app.reminders.share import build_share_link
from tests.strategies_reminders import message_texts, phones

_phone_or_none = st.one_of(
    st.none(), phones().map(normalise_phone).filter(lambda p: p is not None)
)


@given(message_texts(), _phone_or_none)
def test_share_link_round_trip(text: str, phone: str | None) -> None:
    link = build_share_link(text, phone)
    parts = urlsplit(link)
    assert parts.scheme == "https" and parts.netloc == "wa.me"
    assert parts.path == "/" + (phone or "")
    assert parse_qs(parts.query, keep_blank_values=True)["text"][0] == text
