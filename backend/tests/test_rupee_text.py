"""Unit tests for reminders.rupee_text."""

from __future__ import annotations

from pathlib import Path

import pytest

from app.reminders import rupee_text
from app.reminders.rupee_text import format_rupees, parse_rupees


@pytest.mark.parametrize(
    ("paisa", "text"),
    [
        (125000, "Rs. 1,250"),
        (125050, "Rs. 1,250.50"),
        (5, "Rs. 0.05"),
        (0, "Rs. 0"),
        (100, "Rs. 1"),
        (99_999_999_999, "Rs. 999,999,999.99"),
    ],
)
def test_format_and_parse(paisa: int, text: str) -> None:
    assert format_rupees(paisa) == text
    assert parse_rupees(text) == paisa


def test_negative_raises() -> None:
    with pytest.raises(ValueError):
        format_rupees(-1)


@pytest.mark.parametrize("bad", ["", "1,250", "Rs. ", "Rs. 1.5", "Rs. 1,25", "rs. 1", "Rs. 1,250.5"])
def test_malformed_raises(bad: str) -> None:
    with pytest.raises(ValueError):
        parse_rupees(bad)


def test_no_float_arithmetic_in_source() -> None:
    src = Path(rupee_text.__file__).read_text(encoding="utf-8")
    for banned in ("float(", "Decimal", "round("):
        assert banned not in src.replace("No float, Decimal or rounding", "")
