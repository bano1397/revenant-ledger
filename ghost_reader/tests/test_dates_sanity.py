"""Sanity checks for the Date_Parser (full tests are separate tasks)."""
import datetime

import pytest

from ghost_reader.dates import DateParse, format_iso, parse_date_text


@pytest.mark.parametrize(
    "text, expected",
    [
        ("2024-11-12", "2024-11-12"),
        ("12/11/2024", "2024-11-12"),
        ("12.11.2024", "2024-11-12"),
        ("١٢/١١/٢٠٢٤", "2024-11-12"),  # Arabic-Indic digits
        ("۱۲/۱۱/۲۰۲۴", "2024-11-12"),  # Persian/Urdu digits
        ("۱۲ نومبر ۲۰۲۴", "2024-11-12"),
        ("12 Nov 2024", "2024-11-12"),
        ("November 12, 2024", "2024-11-12"),
        ("12 navambar 2024", "2024-11-12"),
        ("29 Feb 2024", "2024-02-29"),
        ("12/11/24", "2024-11-12"),  # D/M/YY means 2000 + YY (Req 6.11)
        ("12-11-24", "2024-11-12"),
    ],
)
def test_parses_to_iso(text, expected):
    assert parse_date_text(text).iso == expected


@pytest.mark.parametrize(
    "text", ["", "   ", "12 Foo 2024", "31 Nov 2024", "29 Feb 2023", "12.11.24", "12 Nov 24", "31/2/26", "12 نومبر", "abc", "1/2/3/4"]
)
def test_unclear(text):
    result = parse_date_text(text)
    assert result.iso is None
    assert result.raw_text == text


def test_default_year_used_only_when_missing():
    assert parse_date_text("12 نومبر", default_year=2024).iso == "2024-11-12"
    assert parse_date_text("12/11", default_year=2023).iso == "2023-11-12"
    assert parse_date_text("12/11/2022", default_year=2023).iso == "2022-11-12"


def test_none_input_and_frozen():
    result = parse_date_text(None)
    assert result == DateParse(iso=None, raw_text="")
    with pytest.raises(Exception):
        result.iso = "x"  # type: ignore[misc]


def test_format_iso_pads():
    assert format_iso(datetime.date(1900, 1, 5)) == "1900-01-05"
