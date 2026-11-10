"""Pure row logic for page-review: missing fields, eligibility, edit validation.

No database access and no imports from `routers`. The ORM `PageRow` satisfies
`RowLike`, and `RowState` is a plain dataclass with the same attribute names so
tests can build rows without a session.
"""

import re
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date as _date
from typing import Any, Protocol

from ghost_reader import parse_date_text

from app.services.messages import ErrorCode, page_error

FIELDS = ("date", "customer", "item", "amount_paisa", "type")

MIN_AMOUNT_PAISA = 1
MAX_AMOUNT_PAISA = 999_999_999_999
MAX_CUSTOMER_LENGTH = 200
MAX_ITEM_LENGTH = 500
ENTRY_TYPES = ("udhaar", "jama")

_ISO_DATE = re.compile(r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$")
_CONFIDENCE_FIELDS = ("amount_paisa", "type", "date")
_UNCLEAR_FIELDS = ("date", "customer", "item", "amount_paisa", "type")


class RowLike(Protocol):
    """What the rules read from a row (Current_Values, confidence, flags, link)."""

    status: str
    customer_id: str | None
    date_current: str | None
    amount_paisa_current: int | None
    type_current: str | None
    date_confidence: str | None
    amount_paisa_confidence: str | None
    type_confidence: str | None
    date_unclear: bool
    customer_unclear: bool
    item_unclear: bool
    amount_paisa_unclear: bool
    type_unclear: bool


@dataclass
class RowState:
    """Database-free row used by tests and pure callers."""

    status: str = "proposed"
    customer_id: str | None = None
    date_current: str | None = None
    amount_paisa_current: int | None = None
    type_current: str | None = None
    date_confidence: str | None = "high"
    amount_paisa_confidence: str | None = "high"
    type_confidence: str | None = "high"
    date_unclear: bool = False
    customer_unclear: bool = False
    item_unclear: bool = False
    amount_paisa_unclear: bool = False
    type_unclear: bool = False


def missing_fields(row: RowLike) -> list[str]:
    """Required fields that are still empty, in the order date, customer, amount, type."""
    missing: list[str] = []
    if row.date_current is None:
        missing.append("date")
    if row.customer_id is None:
        missing.append("customer")
    amount = row.amount_paisa_current
    if amount is None or amount <= 0:
        missing.append("amount_paisa")
    if row.type_current is None:
        missing.append("type")
    return missing


def is_complete(row: RowLike) -> bool:
    return not missing_fields(row)


def ineligible_reason(row: RowLike) -> ErrorCode | None:
    """First reason the row cannot be confirmed in bulk, or None.

    Precedence: ROW_INCOMPLETE, CUSTOMER_UNRESOLVED, UNCLEAR_FIELD, LOW_CONFIDENCE.
    The row status is not considered here; `is_eligible` checks it.
    """
    missing = missing_fields(row)
    if any(name != "customer" for name in missing):
        return ErrorCode.ROW_INCOMPLETE
    if "customer" in missing:
        return ErrorCode.CUSTOMER_UNRESOLVED
    if any(getattr(row, f"{name}_unclear") for name in _UNCLEAR_FIELDS):
        return ErrorCode.UNCLEAR_FIELD
    if any(getattr(row, f"{name}_confidence") != "high" for name in _CONFIDENCE_FIELDS):
        return ErrorCode.LOW_CONFIDENCE
    return None


def is_eligible(row: RowLike) -> bool:
    """True for a `proposed` row that confirm-all may confirm."""
    return row.status == "proposed" and ineligible_reason(row) is None


def _bad(code: ErrorCode):
    return page_error(422, code)


def _validate_amount(value: Any) -> int:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise _bad(ErrorCode.INVALID_AMOUNT)
    if isinstance(value, float):
        raise _bad(ErrorCode.FLOAT_MONEY_VALUE)
    if not MIN_AMOUNT_PAISA <= value <= MAX_AMOUNT_PAISA:
        raise _bad(ErrorCode.INVALID_AMOUNT)
    return value


def _validate_date(value: Any, default_year: int | None) -> str:
    if not isinstance(value, str):
        raise _bad(ErrorCode.INVALID_DATE_FORMAT)
    text = value.strip()
    if _ISO_DATE.match(text):
        try:
            _date.fromisoformat(text)
        except ValueError:
            raise _bad(ErrorCode.INVALID_DATE_FORMAT) from None
        return text
    iso = parse_date_text(text, default_year).iso
    if iso is None:
        raise _bad(ErrorCode.INVALID_DATE_FORMAT)
    return iso


def _validate_type(value: Any) -> str:
    if not isinstance(value, str) or value not in ENTRY_TYPES:
        raise _bad(ErrorCode.INVALID_ENTRY_TYPE)
    return value


def _validate_text(value: Any, *, minimum: int, maximum: int) -> str:
    if not isinstance(value, str):
        raise _bad(ErrorCode.VALIDATION_ERROR)
    stripped = value.strip()
    if not minimum <= len(stripped) <= maximum:
        raise _bad(ErrorCode.VALIDATION_ERROR)
    return stripped


def validate_patch(raw: Mapping[str, Any], default_year: int | None) -> dict[str, str | int]:
    """Validate and normalise an edit body; raises `page_error` (HTTP 422).

    Returns only the supplied fields with normalised values (ISO date, stripped
    text). Does not compare against the row; the caller skips unchanged values.
    """
    if any(key not in FIELDS for key in raw):
        raise _bad(ErrorCode.VALIDATION_ERROR)
    if not raw:
        raise _bad(ErrorCode.NO_FIELDS_TO_UPDATE)
    if any(value is None for value in raw.values()):
        raise _bad(ErrorCode.VALIDATION_ERROR)

    result: dict[str, str | int] = {}
    for name in FIELDS:  # fixed order
        if name not in raw:
            continue
        value = raw[name]
        if name == "date":
            result[name] = _validate_date(value, default_year)
        elif name == "customer":
            result[name] = _validate_text(value, minimum=1, maximum=MAX_CUSTOMER_LENGTH)
        elif name == "item":
            result[name] = _validate_text(value, minimum=0, maximum=MAX_ITEM_LENGTH)
        elif name == "amount_paisa":
            result[name] = _validate_amount(value)
        else:
            result[name] = _validate_type(value)
    return result
