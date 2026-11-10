"""Message_Catalog: completeness, bilingual consistency and page_error output.

Validates: Requirements 8.12, 8.18, 8.33, 10.30
"""

import re

import pytest
from fastapi import HTTPException

from app.services.messages import CATALOG, ErrorCode, notice, page_error

_PLACEHOLDER = re.compile(r"\{(\w+)\}")
_URDU_CHAR = re.compile("[\u0600-\u06ff]")


def test_catalog_keys_equal_error_codes() -> None:
    assert set(CATALOG) == set(ErrorCode)


@pytest.mark.parametrize("code", list(ErrorCode))
def test_texts_are_non_empty(code: ErrorCode) -> None:
    message = CATALOG[code]
    assert message.en.strip()
    assert message.ur.strip()


@pytest.mark.parametrize("code", list(ErrorCode))
def test_urdu_text_contains_urdu_script(code: ErrorCode) -> None:
    assert _URDU_CHAR.search(CATALOG[code].ur)


@pytest.mark.parametrize("code", list(ErrorCode))
def test_placeholders_match_between_languages(code: ErrorCode) -> None:
    message = CATALOG[code]
    assert set(_PLACEHOLDER.findall(message.en)) == set(_PLACEHOLDER.findall(message.ur))


def test_reader_busy_exact_texts() -> None:
    message = CATALOG[ErrorCode.READER_BUSY]
    assert message.en == "Reader is busy, try again in a minute"
    assert message.ur == "ریڈر مصروف ہے، ایک منٹ بعد دوبارہ کوشش کریں"


def test_page_error_carries_texts_optional_keys_and_headers() -> None:
    exc = page_error(
        409,
        ErrorCode.ROW_INCOMPLETE,
        page_id="p1",
        retry_after_seconds=30,
        missing_fields=["date", "amount_paisa"],
        headers={"Retry-After": "30"},
    )
    assert isinstance(exc, HTTPException)
    assert exc.status_code == 409
    assert exc.headers == {"Retry-After": "30"}
    detail = exc.detail
    assert detail["error_code"] == "ROW_INCOMPLETE"
    assert detail["message"] == "This row is incomplete, fill in: date, amount_paisa"
    assert "date, amount_paisa" in detail["message_ur"]
    assert detail["page_id"] == "p1"
    assert detail["retry_after_seconds"] == 30
    assert detail["missing_fields"] == ["date", "amount_paisa"]


def test_page_error_omits_unset_optional_keys() -> None:
    exc = page_error(404, ErrorCode.PAGE_NOT_FOUND)
    detail = exc.detail
    assert set(detail) == {"error_code", "message", "message_ur"}
    assert detail["message"] == "Page not found"
    assert exc.headers is None


def test_page_error_fills_placeholders_in_both_languages() -> None:
    exc = page_error(413, ErrorCode.IMAGE_TOO_LARGE, max_mb=10)
    assert "10" in exc.detail["message"]
    assert "10" in exc.detail["message_ur"]
    assert "{" not in exc.detail["message"] + exc.detail["message_ur"]


def test_notice_shape() -> None:
    result = notice(ErrorCode.CORRECTION_LOG_FAILED)
    assert result["code"] == "CORRECTION_LOG_FAILED"
    assert result["message"] == CATALOG[ErrorCode.CORRECTION_LOG_FAILED].en
    assert result["message_ur"] == CATALOG[ErrorCode.CORRECTION_LOG_FAILED].ur
