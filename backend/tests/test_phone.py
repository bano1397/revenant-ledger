"""Unit tests for reminders.phone.normalise_phone."""

import pytest

from app.reminders.phone import normalise_phone


@pytest.mark.parametrize(
    "raw",
    [
        "0300 1234567",
        "+92 300 1234567",
        "0092-300-1234567",
        "(0300) 123 4567",
        "923001234567",
        "۰۳۰۰۱۲۳۴۵۶۷",  # Extended Arabic-Indic
        "٠٣٠٠١٢٣٤٥٦٧",  # Arabic-Indic
    ],
)
def test_pakistani_formats_normalise(raw: str) -> None:
    assert normalise_phone(raw) == "923001234567"


@pytest.mark.parametrize(
    "raw",
    ["", "   ", "92+3001234567", "0300abc4567", "1234567", "1234567890123456", "+", "00"],
)
def test_invalid_inputs_return_none(raw: str) -> None:
    assert normalise_phone(raw) is None


def test_custom_country_code() -> None:
    assert normalise_phone("0171 2345678", "49") == "491712345678"


def test_boundary_lengths() -> None:
    assert normalise_phone("12345678") == "12345678"
    assert normalise_phone("123456789012345") == "123456789012345"
