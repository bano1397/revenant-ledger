"""Unit tests for reminders/share.py (Share_Link and Share_Object).

Requirements: 5.10, 5.11, 5.12, 5.20, 5.21, 5.22.
"""
from __future__ import annotations

from datetime import datetime, timezone
from urllib.parse import parse_qs, urlsplit

import pytest

from app.models.reminder import Reminder
from app.reminders.share import (
    ShareObject,
    build_share_link,
    build_share_object,
)

PHONE = "923001234567"


def _decoded_text(link: str) -> str:
    return parse_qs(urlsplit(link).query, keep_blank_values=True)["text"][0]


def _reminder(status: str, *, proof: bool, text: str = "Assalam o Alaikum Ahmed,") -> Reminder:
    link = build_share_link(text, PHONE) if status == "approved" else None
    return Reminder(
        id="rem-1",
        customer_id="cust-1",
        status=status,
        language="roman_urdu",
        message_text=text,
        balance_paisa=125000,
        oldest_unpaid_date="2026-10-03",
        days_overdue=5,
        oldest_unpaid_entry_id="entry-1",
        proof_source="page:p1:row3" if proof else "manual",
        proof_available=proof,
        proof_filename="reminder-ahmed-proof.png" if proof else None,
        share_link=link,
        approved_at=datetime(2026, 10, 8, tzinfo=timezone.utc) if link else None,
    )


# ---------------------------------------------------------------- share link


def test_link_with_phone_puts_digits_in_path() -> None:
    link = build_share_link("hello", PHONE)
    assert link == "https://wa.me/923001234567?text=hello"
    assert urlsplit(link).path == "/923001234567"


@pytest.mark.parametrize("phone", [None, ""])
def test_link_without_phone_has_empty_path(phone: str | None) -> None:
    link = build_share_link("hello", phone)
    assert link == "https://wa.me/?text=hello"
    assert urlsplit(link).path == "/"


def test_newline_becomes_percent_0a() -> None:
    link = build_share_link("line one\nline two", None)
    assert "%0A" in link
    assert "\n" not in link
    assert _decoded_text(link) == "line one\nline two"


@pytest.mark.parametrize(
    ("char", "encoded"),
    [("&", "%26"), ("+", "%2B"), ("#", "%23"), ("=", "%3D"), ("%", "%25"),
     (" ", "%20"), ("/", "%2F"), ("?", "%3F")],
)
def test_reserved_characters_are_escaped(char: str, encoded: str) -> None:
    text = f"a{char}b"
    link = build_share_link(text, PHONE)
    query = urlsplit(link).query
    assert query == f"text=a{encoded}b"
    assert _decoded_text(link) == text


def test_urdu_letters_become_utf8_percent_bytes() -> None:
    text = "السلام علیکم"
    link = build_share_link(text, PHONE)
    assert link.isascii()
    # "ا" is U+0627, UTF-8 D8 A7
    assert "%D8%A7" in link
    assert _decoded_text(link) == text


def test_full_message_with_isolates_round_trips() -> None:
    text = (
        "السلام علیکم \u2068Ahmed\u2069،\n\n"
        "آپ کے ذمے \u2068Rs. 1,250\u2069 باقی ہیں۔ 🙏 & = # + %"
    )
    link = build_share_link(text, None)
    assert link.isascii()
    assert _decoded_text(link) == text


# -------------------------------------------------------------- share object


@pytest.mark.parametrize("status", ["draft", "discarded"])
@pytest.mark.parametrize("proof", [True, False])
def test_non_approved_has_null_link_and_text(status: str, proof: bool) -> None:
    share = build_share_object(_reminder(status, proof=proof))
    assert share.share_link is None
    assert share.share_text is None
    if proof:
        assert share.proof_url == "/reminders/rem-1/proof"
        assert share.proof_filename == "reminder-ahmed-proof.png"
        assert share.proof_content_type == "image/png"
    else:
        assert share.proof_url is None
        assert share.proof_filename is None
        assert share.proof_content_type is None


def test_approved_carries_link_and_exact_text() -> None:
    text = "  Assalam o Alaikum Ahmed,\n\nRs. 1,250 & more  "
    reminder = _reminder("approved", proof=True, text=text)
    share = build_share_object(reminder)
    assert share.share_link == reminder.share_link
    assert share.share_text == text
    assert _decoded_text(share.share_link) == share.share_text
    assert share.proof_url == "/reminders/rem-1/proof"
    assert share.proof_filename == reminder.proof_filename
    assert share.proof_content_type == "image/png"


def test_approved_without_proof_has_null_proof_fields() -> None:
    share = build_share_object(_reminder("approved", proof=False))
    assert share.share_link is not None
    assert share.share_text is not None
    assert (share.proof_url, share.proof_filename, share.proof_content_type) == (
        None, None, None,
    )


def test_stray_share_link_on_draft_is_not_exposed() -> None:
    reminder = _reminder("draft", proof=False)
    reminder.share_link = "https://wa.me/?text=leak"
    assert build_share_object(reminder).share_link is None


def test_share_object_dict_has_exact_keys_and_is_stable() -> None:
    reminder = _reminder("approved", proof=True)
    first = build_share_object(reminder)
    second = build_share_object(reminder)
    assert isinstance(first, ShareObject)
    assert first == second
    assert set(first.as_dict()) == {
        "share_link", "share_text", "proof_url", "proof_filename", "proof_content_type",
    }
