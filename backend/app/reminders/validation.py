"""Ordered request validation for reminders (Req 3.22, 3.23, 5.2, 7.2).

Request bodies are lenient models (fields typed ``Any``), so the error
precedence required by the spec is decided here, not by pydantic.
Every function raises an ``HTTPException`` built from the Message_Catalog.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from fastapi import HTTPException

from app.services.messages import ErrorCode, page_error

LANGUAGES = ("urdu", "roman_urdu")
STATUSES = ("draft", "approved", "discarded")
SHOP_NAME_MAX = 100
MESSAGE_TEXT_MAX = 1000


@dataclass(frozen=True)
class ValidatedDraft:
    customer_id: str
    shop_name: str | None
    include_proof_note: bool


def _extras(body: Any) -> dict[str, Any]:
    if isinstance(body, dict):
        return body
    return dict(getattr(body, "model_extra", None) or {})


def _fields_set(body: Any) -> set[str]:
    if isinstance(body, dict):
        return set(body)
    return set(getattr(body, "model_fields_set", set()))


def _value(body: Any, name: str, default: Any = None) -> Any:
    if name not in _fields_set(body):
        return default
    if isinstance(body, dict):
        return body[name]
    return getattr(body, name, default)


def reject_bad_money_fields(body: Any) -> None:
    """VALIDATION_ERROR when any ``*_paisa`` key holds a float, string or bool.

    Integers are ignored: no endpoint accepts money.
    """
    for key, value in _extras(body).items():
        if str(key).endswith("_paisa") and (
            isinstance(value, bool) or not isinstance(value, int)
        ):
            raise page_error(422, ErrorCode.VALIDATION_ERROR)


def validate_draft_body(body: Any) -> ValidatedDraft:
    """Check 22 of Req 3.23: INVALID_REQUEST for customer_id, shop_name, include_proof_note."""
    invalid = page_error(422, ErrorCode.INVALID_REQUEST)

    customer_id = _value(body, "customer_id")
    if not isinstance(customer_id, str) or not customer_id.strip():
        raise invalid

    shop_name = _value(body, "shop_name")
    if shop_name is not None:
        if not isinstance(shop_name, str):
            raise invalid
        shop_name = shop_name.strip()
        if not 1 <= len(shop_name) <= SHOP_NAME_MAX:
            raise invalid

    include = _value(body, "include_proof_note", True)
    if not isinstance(include, bool):
        raise invalid

    return ValidatedDraft(customer_id, shop_name, include)


def validate_language(value: Any) -> str:
    """Check 2 of Req 3.23: INVALID_LANGUAGE unless ``urdu`` or ``roman_urdu``."""
    if not isinstance(value, str) or value not in LANGUAGES:
        raise page_error(422, ErrorCode.INVALID_LANGUAGE)
    return value


def validate_message_text(value: Any) -> str:
    """MESSAGE_TEXT_INVALID unless a 1..1000 char, non-blank, UTF-8 encodable string.

    The text is returned exactly as supplied (no trimming).
    """
    if not isinstance(value, str) or not value.strip() or len(value) > MESSAGE_TEXT_MAX:
        raise page_error(422, ErrorCode.MESSAGE_TEXT_INVALID)
    try:
        value.encode("utf-8")
    except UnicodeEncodeError:
        raise page_error(422, ErrorCode.MESSAGE_TEXT_INVALID) from None
    return value


def validate_status_filter(value: str | None) -> str | None:
    """INVALID_STATUS for a ``status`` filter outside draft/approved/discarded."""
    if value is None:
        return None
    if value not in STATUSES:
        raise page_error(422, ErrorCode.INVALID_STATUS)
    return value


def error_code_of(exc: HTTPException) -> str:
    """Test/helper: the ``error_code`` carried by an error built here."""
    return exc.detail["error_code"]
