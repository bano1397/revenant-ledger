"""Property test for Display_Date formatting (PBT-RV-9)."""
from __future__ import annotations

import locale
import re
from datetime import date

from hypothesis import given, strategies as st

from app.reminders.display_date import (
    MONTHS_EN,
    MONTHS_UR,
    format_display_date,
    parse_display_date,
)

_DATES = st.dates(min_value=date(1000, 1, 1), max_value=date(9999, 12, 31))
_LANGS = st.sampled_from(["urdu", "roman_urdu"])


def _other_locale() -> str | None:
    """Return a locale name that can be set, other than the current one."""
    current = locale.setlocale(locale.LC_ALL)
    for name in ("de_DE.UTF-8", "fr_FR.UTF-8", "tr_TR.UTF-8", "ur_PK.UTF-8", "C"):
        if name == current:
            continue
        try:
            locale.setlocale(locale.LC_ALL, name)
        except locale.Error:
            continue
        locale.setlocale(locale.LC_ALL, current)
        return name
    return None


# Feature: reminders-and-voice, Property 14: Display_Date formatting round trip
# (PBT-RV-9)
# **Validates: Requirements 6.6, 6.13, 11.24**
@given(d=_DATES, language=_LANGS)
def test_display_date_round_trip(d: date, language: str) -> None:
    text = format_display_date(d, language)
    assert parse_display_date(text, language) == d

    day, month, year = text.split(" ")
    assert re.fullmatch(r"[1-9][0-9]?", day)
    assert re.fullmatch(r"[0-9]{4}", year)
    assert text.replace(month, "").isascii()
    table = MONTHS_UR if language == "urdu" else MONTHS_EN
    assert month == table[d.month - 1]

    other = _other_locale()
    if other is not None:
        current = locale.setlocale(locale.LC_ALL)
        try:
            locale.setlocale(locale.LC_ALL, other)
            assert format_display_date(d, language) == text
        finally:
            locale.setlocale(locale.LC_ALL, current)
