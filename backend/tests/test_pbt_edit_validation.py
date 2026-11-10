"""Property 8 (pure half): `validate_patch` accepts normalised values, rejects the rest.

Feature: page-review, Property 8.
"""

import datetime

import pytest
from fastapi import HTTPException
from hypothesis import given, settings
from hypothesis import strategies as st

from app.services.row_rules import (
    MAX_AMOUNT_PAISA,
    MAX_CUSTOMER_LENGTH,
    MAX_ITEM_LENGTH,
    validate_patch,
)

URDU_DIGITS = "۰۱۲۳۴۵۶۷۸۹"
URDU_MONTHS = [
    "جنوری", "فروری", "مارچ", "اپریل", "مئی", "جون",
    "جولائی", "اگست", "ستمبر", "اکتوبر", "نومبر", "دسمبر",
]  # fmt: skip

_SETTINGS = settings(max_examples=100, deadline=None)


def _urdu(number: int, width: int = 1) -> str:
    return "".join(URDU_DIGITS[int(c)] for c in str(number).zfill(width))


def _code(exc: HTTPException) -> str:
    return exc.detail["error_code"]


def _reject(raw: dict, expected: str | None = None) -> None:
    with pytest.raises(HTTPException) as info:
        validate_patch(raw, 2024)
    assert info.value.status_code == 422
    if expected is not None:
        assert _code(info.value) == expected


# ---- generators -------------------------------------------------------------

real_dates = st.dates(min_value=datetime.date(1900, 1, 1), max_value=datetime.date(2100, 12, 31))
valid_amounts = st.integers(min_value=1, max_value=MAX_AMOUNT_PAISA)
valid_types = st.sampled_from(["udhaar", "jama"])
_letters = st.characters(whitelist_categories=("L", "N"))
_core = st.text(_letters, min_size=1, max_size=30)
_pad = st.text(st.sampled_from([" ", "\t", "\n"]), max_size=3)


@st.composite
def date_inputs(draw) -> tuple[str, str]:
    """(input text, expected ISO) in ISO, Urdu-digit numeric or Urdu month-name form."""
    d = draw(real_dates)
    form = draw(st.sampled_from(["iso", "urdu_dmy", "urdu_month"]))
    if form == "iso":
        return d.isoformat(), d.isoformat()
    if form == "urdu_dmy":
        text = f"{_urdu(d.day)}/{_urdu(d.month)}/{_urdu(d.year)}"
    else:
        text = f"{_urdu(d.day)} {URDU_MONTHS[d.month - 1]} {_urdu(d.year)}"
    return text, d.isoformat()


@st.composite
def impossible_dates(draw) -> str:
    kind = draw(st.sampled_from(["iso_day", "iso_feb", "urdu_day", "urdu_month", "garbage"]))
    year = draw(st.integers(1900, 2100))
    if kind == "iso_day":
        return f"{year}-01-{draw(st.integers(32, 99))}"
    if kind == "iso_feb":
        day = draw(st.integers(30, 31))
        return f"{year}-02-{day}"
    if kind == "urdu_day":
        return f"{_urdu(draw(st.integers(32, 99)))}/{_urdu(1)}/{_urdu(year)}"
    if kind == "urdu_month":
        return f"{_urdu(1)}/{_urdu(draw(st.integers(13, 99)))}/{_urdu(year)}"
    return draw(st.sampled_from(["", "   ", "kal", "نومبر", "abc def", "2024-13-45x"]))


# ---- accepted values --------------------------------------------------------


@_SETTINGS
@given(valid_amounts)
def test_valid_amount_is_returned_unchanged(amount: int) -> None:
    """**Validates: Requirements 3.6, 3.7**"""
    assert validate_patch({"amount_paisa": amount}, None) == {"amount_paisa": amount}


@_SETTINGS
@given(valid_types)
def test_valid_type_is_returned_unchanged(entry_type: str) -> None:
    """**Validates: Requirements 3.6, 3.9**"""
    assert validate_patch({"type": entry_type}, None) == {"type": entry_type}


@_SETTINGS
@given(date_inputs(), _pad, _pad)
def test_valid_dates_normalise_to_iso(case: tuple[str, str], left: str, right: str) -> None:
    """**Validates: Requirements 3.6, 3.8**"""
    text, iso = case
    assert validate_patch({"date": f"{left}{text}{right}"}, None) == {"date": iso}


@_SETTINGS
@given(
    st.dates(min_value=datetime.date(1900, 1, 1), max_value=datetime.date(2100, 12, 31)),
    st.sampled_from(["numeric", "month"]),
)
def test_date_without_year_uses_default_year(d: datetime.date, form: str) -> None:
    """**Validates: Requirements 3.8**"""
    default_year = 2024  # a leap year, so every month/day pair is real
    iso = d.replace(year=default_year).isoformat()
    text = (
        f"{_urdu(d.day)}/{_urdu(d.month)}"
        if form == "numeric"
        else f"{_urdu(d.day)} {URDU_MONTHS[d.month - 1]}"
    )
    assert validate_patch({"date": text}, default_year) == {"date": iso}


@_SETTINGS
@given(_core, _pad, _pad)
def test_valid_customer_is_stripped(core: str, left: str, right: str) -> None:
    """**Validates: Requirements 3.6, 3.10**"""
    padded = f"{left}{core}{right}"[: MAX_CUSTOMER_LENGTH + 10]
    result = validate_patch({"customer": padded}, None)
    assert result == {"customer": padded.strip()}


@_SETTINGS
@given(st.text(_letters, max_size=MAX_ITEM_LENGTH), _pad, _pad)
def test_valid_item_is_stripped_and_may_be_empty(core: str, left: str, right: str) -> None:
    """**Validates: Requirements 3.6, 3.10**"""
    padded = f"{left}{core}{right}"
    assert validate_patch({"item": padded}, None) == {"item": padded.strip()}


@_SETTINGS
@given(
    valid_amounts,
    valid_types,
    date_inputs(),
    _core,
    st.text(_letters, max_size=40),
)
def test_all_fields_together_are_normalised(amount, entry_type, date_case, customer, item) -> None:
    """**Validates: Requirements 3.6**"""
    text, iso = date_case
    raw = {
        "item": item,
        "type": entry_type,
        "customer": customer,
        "amount_paisa": amount,
        "date": text,
    }
    assert validate_patch(raw, None) == {
        "date": iso,
        "customer": customer.strip(),
        "item": item.strip(),
        "amount_paisa": amount,
        "type": entry_type,
    }


# ---- rejected values --------------------------------------------------------


@_SETTINGS
@given(st.floats(allow_nan=True, allow_infinity=True))
def test_float_amount_is_rejected(value: float) -> None:
    """**Validates: Requirements 3.7, 9.2**"""
    _reject({"amount_paisa": value}, "FLOAT_MONEY_VALUE")


@_SETTINGS
@given(
    st.one_of(
        st.booleans(),
        st.text(max_size=20),
        st.integers(max_value=0),
        st.integers(min_value=MAX_AMOUNT_PAISA + 1),
        st.lists(st.integers(), max_size=3),
        st.dictionaries(st.text(max_size=3), st.integers(), max_size=2),
    )
)
def test_non_integer_zero_negative_or_over_ceiling_amount_is_rejected(value) -> None:
    """**Validates: Requirements 3.7, 9.2**"""
    _reject({"amount_paisa": value}, "INVALID_AMOUNT")


@_SETTINGS
@given(st.one_of(impossible_dates(), st.integers(), st.booleans(), st.floats()))
def test_invalid_date_is_rejected(value) -> None:
    """**Validates: Requirements 3.8**"""
    _reject({"date": value}, "INVALID_DATE_FORMAT")


@_SETTINGS
@given(
    st.one_of(
        st.text(max_size=12).filter(lambda s: s not in ("udhaar", "jama")),
        st.sampled_from(["Udhaar", "JAMA", " jama", "udhaar "]),
        st.integers(),
        st.booleans(),
    )
)
def test_bad_entry_type_is_rejected(value) -> None:
    """**Validates: Requirements 3.9**"""
    _reject({"type": value}, "INVALID_ENTRY_TYPE")


@_SETTINGS
@given(
    st.one_of(
        st.text(st.sampled_from([" ", "\t", "\n"]), max_size=5),
        st.text(_letters, min_size=MAX_CUSTOMER_LENGTH + 1, max_size=MAX_CUSTOMER_LENGTH + 50),
        st.integers(),
        st.booleans(),
    )
)
def test_empty_or_overlong_customer_is_rejected(value) -> None:
    """**Validates: Requirements 3.10**"""
    _reject({"customer": value}, "VALIDATION_ERROR")


@_SETTINGS
@given(
    st.one_of(
        st.text(_letters, min_size=MAX_ITEM_LENGTH + 1, max_size=MAX_ITEM_LENGTH + 50),
        st.integers(),
        st.booleans(),
    )
)
def test_overlong_item_is_rejected(value) -> None:
    """**Validates: Requirements 3.10**"""
    _reject({"item": value}, "VALIDATION_ERROR")


@_SETTINGS
@given(st.sampled_from(["date", "customer", "item", "amount_paisa", "type"]))
def test_null_value_is_rejected(field: str) -> None:
    """**Validates: Requirements 3.11, 9.2**"""
    _reject({field: None}, "VALIDATION_ERROR")


@_SETTINGS
@given(
    st.sampled_from(["date", "customer", "item", "amount_paisa", "type"]),
    st.text(_letters, min_size=1, max_size=8),
)
def test_unknown_field_is_rejected(valid_field: str, unknown: str) -> None:
    """**Validates: Requirements 3.6**"""
    key = f"x_{unknown}"
    _reject({key: 1}, "VALIDATION_ERROR")
    _reject({valid_field: None, key: 1}, "VALIDATION_ERROR")


def test_empty_body_is_rejected() -> None:
    """**Validates: Requirements 3.12**"""
    _reject({}, "NO_FIELDS_TO_UPDATE")


@_SETTINGS
@given(valid_amounts, st.sampled_from([0.5, 100.5, True, "100", -1, MAX_AMOUNT_PAISA + 1]))
def test_one_invalid_field_rejects_the_whole_patch(good: int, bad) -> None:
    """**Validates: Requirements 3.7, 9.2**"""
    with pytest.raises(HTTPException) as info:
        validate_patch({"type": "udhaar", "amount_paisa": bad, "customer": "Ali"}, None)
    assert info.value.status_code == 422
    assert validate_patch({"amount_paisa": good}, None) == {"amount_paisa": good}


def test_boundary_amounts() -> None:
    """**Validates: Requirements 3.7**"""
    assert validate_patch({"amount_paisa": 1}, None) == {"amount_paisa": 1}
    assert validate_patch({"amount_paisa": MAX_AMOUNT_PAISA}, None) == {
        "amount_paisa": MAX_AMOUNT_PAISA
    }
    _reject({"amount_paisa": 0}, "INVALID_AMOUNT")
    _reject({"amount_paisa": MAX_AMOUNT_PAISA + 1}, "INVALID_AMOUNT")
    _reject({"amount_paisa": 100.5}, "FLOAT_MONEY_VALUE")
    _reject({"amount_paisa": True}, "INVALID_AMOUNT")
    _reject({"amount_paisa": "100"}, "INVALID_AMOUNT")
