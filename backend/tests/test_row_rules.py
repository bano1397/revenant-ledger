"""Unit tests for services/row_rules.py (no database)."""

import pytest
from fastapi import HTTPException

from app.services.messages import ErrorCode
from app.services.row_rules import (
    RowState,
    ineligible_reason,
    is_complete,
    is_eligible,
    missing_fields,
    validate_patch,
)


def complete_row(**overrides) -> RowState:
    values = dict(
        status="proposed",
        customer_id="c1",
        date_current="2024-11-05",
        amount_paisa_current=50000,
        type_current="udhaar",
    )
    values.update(overrides)
    return RowState(**values)


def code_of(raw, default_year=2024) -> str:
    with pytest.raises(HTTPException) as info:
        validate_patch(raw, default_year)
    return str(info.value.detail["error_code"])


# --- missing fields -------------------------------------------------------


def test_missing_fields_order_when_all_empty():
    assert missing_fields(RowState()) == ["date", "customer", "amount_paisa", "type"]


def test_complete_row_has_nothing_missing():
    row = complete_row()
    assert missing_fields(row) == []
    assert is_complete(row)


@pytest.mark.parametrize("amount", [0, -5, None])
def test_non_positive_or_null_amount_is_missing(amount):
    assert missing_fields(complete_row(amount_paisa_current=amount)) == ["amount_paisa"]


def test_unresolved_customer_link_is_missing():
    assert missing_fields(complete_row(customer_id=None)) == ["customer"]


# --- eligibility ----------------------------------------------------------


def test_clean_proposed_row_is_eligible():
    row = complete_row()
    assert ineligible_reason(row) is None
    assert is_eligible(row)


@pytest.mark.parametrize("status", ["confirmed", "rejected"])
def test_non_proposed_row_is_not_eligible(status):
    assert not is_eligible(complete_row(status=status))


def test_incomplete_row_reason():
    assert ineligible_reason(complete_row(date_current=None)) == ErrorCode.ROW_INCOMPLETE


def test_customer_unresolved_reason():
    assert ineligible_reason(complete_row(customer_id=None)) == ErrorCode.CUSTOMER_UNRESOLVED


def test_unclear_field_reason():
    assert ineligible_reason(complete_row(item_unclear=True)) == ErrorCode.UNCLEAR_FIELD


@pytest.mark.parametrize("field", ["date", "amount_paisa", "type"])
@pytest.mark.parametrize("level", ["medium", "low", None])
def test_low_confidence_reason(field, level):
    row = complete_row(**{f"{field}_confidence": level})
    assert ineligible_reason(row) == ErrorCode.LOW_CONFIDENCE
    assert not is_eligible(row)


def test_precedence_incomplete_over_customer_unresolved():
    row = complete_row(customer_id=None, amount_paisa_current=None, date_unclear=True)
    assert ineligible_reason(row) == ErrorCode.ROW_INCOMPLETE


def test_precedence_customer_unresolved_over_unclear():
    row = complete_row(customer_id=None, date_unclear=True, type_confidence="low")
    assert ineligible_reason(row) == ErrorCode.CUSTOMER_UNRESOLVED


def test_precedence_unclear_over_low_confidence():
    row = complete_row(customer_unclear=True, amount_paisa_confidence="low")
    assert ineligible_reason(row) == ErrorCode.UNCLEAR_FIELD


# --- validate_patch -------------------------------------------------------


def test_valid_patch_is_normalised():
    result = validate_patch(
        {
            "amount_paisa": 12500,
            "type": "jama",
            "date": "2024-11-05",
            "customer": "  Ali  ",
            "item": " doodh ",
        },
        2024,
    )
    assert result == {
        "date": "2024-11-05",
        "customer": "Ali",
        "item": "doodh",
        "amount_paisa": 12500,
        "type": "jama",
    }


def test_empty_item_is_allowed():
    assert validate_patch({"item": "   "}, 2024) == {"item": ""}


def test_urdu_digit_date_normalised():
    assert validate_patch({"date": "۰۵-۱۱-۲۰۲۴"}, 2024) == {"date": "2024-11-05"}


def test_urdu_month_name_date_normalised():
    assert validate_patch({"date": "۵ نومبر ۲۰۲۴"}, 2024) == {"date": "2024-11-05"}


def test_urdu_month_uses_default_year():
    assert validate_patch({"date": "۵ نومبر"}, 2023) == {"date": "2023-11-05"}


def test_empty_body():
    assert code_of({}) == "NO_FIELDS_TO_UPDATE"


@pytest.mark.parametrize("raw", [{"bogus": 1}, {"amount_paisa": 5, "id": "x"}])
def test_unknown_key(raw):
    assert code_of(raw) == "VALIDATION_ERROR"


@pytest.mark.parametrize("name", ["date", "customer", "item", "amount_paisa", "type"])
def test_null_value(name):
    assert code_of({name: None}) == "VALIDATION_ERROR"


def test_float_amount():
    assert code_of({"amount_paisa": 100.5}) == "FLOAT_MONEY_VALUE"


@pytest.mark.parametrize("amount", [True, "100", 0, -1, 1_000_000_000_000])
def test_invalid_amount(amount):
    assert code_of({"amount_paisa": amount}) == "INVALID_AMOUNT"


@pytest.mark.parametrize("amount", [1, 999_999_999_999])
def test_amount_bounds_accepted(amount):
    assert validate_patch({"amount_paisa": amount}, 2024) == {"amount_paisa": amount}


@pytest.mark.parametrize("value", ["2024-02-30", "garbage", "", 20241105, True])
def test_invalid_date(value):
    assert code_of({"date": value}) == "INVALID_DATE_FORMAT"


@pytest.mark.parametrize("value", ["credit", "UDHAAR", "", 1, True])
def test_invalid_type(value):
    assert code_of({"type": value}) == "INVALID_ENTRY_TYPE"


@pytest.mark.parametrize(
    "raw",
    [
        {"customer": "   "},
        {"customer": "a" * 201},
        {"customer": 5},
        {"item": "x" * 501},
        {"item": 7},
    ],
)
def test_invalid_text(raw):
    assert code_of(raw) == "VALIDATION_ERROR"


def test_text_length_limits_accepted():
    result = validate_patch({"customer": "a" * 200, "item": "b" * 500}, 2024)
    assert len(result["customer"]) == 200 and len(result["item"]) == 500
