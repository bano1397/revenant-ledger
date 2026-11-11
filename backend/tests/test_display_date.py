"""Unit tests for reminders/display_date.py."""
from __future__ import annotations

import re
from datetime import date

import pytest

from app.reminders.display_date import (
    MONTHS_EN,
    MONTHS_UR,
    format_display_date,
    parse_display_date,
)


def test_roman_urdu_examples() -> None:
    assert format_display_date(date(2026, 10, 3), "roman_urdu") == "3 October 2026"
    assert format_display_date(date(2026, 1, 15), "roman_urdu") == "15 January 2026"


def test_urdu_examples() -> None:
    assert format_display_date(date(2026, 10, 3), "urdu") == "3 اکتوبر 2026"
    assert format_display_date(date(2026, 1, 15), "urdu") == "15 جنوری 2026"


def test_urdu_month_names_in_order() -> None:
    expected = "جنوری فروری مارچ اپریل مئی جون جولائی اگست ستمبر اکتوبر نومبر دسمبر".split()
    assert list(MONTHS_UR) == expected
    assert len(MONTHS_EN) == 12


def test_year_1000_has_four_digits() -> None:
    assert format_display_date(date(1000, 1, 1), "roman_urdu") == "1 January 1000"


def test_no_iso_date_or_urdu_numerals() -> None:
    for lang in ("urdu", "roman_urdu"):
        text = format_display_date(date(2026, 11, 2), lang)  # type: ignore[arg-type]
        assert not re.search(r"\d{4}-\d{2}-\d{2}", text)
        assert not re.search("[۰-۹٠-٩]", text)


@pytest.mark.parametrize("lang", ["urdu", "roman_urdu"])
def test_round_trip_and_bad_input(lang: str) -> None:
    d = date(2026, 12, 31)
    assert parse_display_date(format_display_date(d, lang), lang) == d  # type: ignore[arg-type]
    for bad in ("", "03 October 2026", "3 Foo 2026", "2026-10-03", "31 فروری"):
        with pytest.raises(ValueError):
            parse_display_date(bad, lang)  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        parse_display_date("30 February 2026", "roman_urdu")
