"""Message_Catalog entries added by reminders-and-voice.

Validates: Requirements 6.10, 11.18
"""

import re

import pytest

from app.services.messages import CATALOG, ErrorCode, page_error

_URDU_CHAR = re.compile("[\u0600-\u06ff]")

# code -> (English text, Urdu text), as in the design's Error Handling table.
SPEC_CODES: dict[str, tuple[str, str]] = {
    "INVALID_PHONE": ("The phone number is not valid", "فون نمبر درست نہیں ہے"),
    "CUSTOMER_DO_NOT_REMIND": (
        "This customer is marked do not remind",
        "اس گاہک کو یاد دہانی نہ بھیجنے کا نشان لگا ہوا ہے",
    ),
    "NO_BALANCE_DUE": (
        "This customer has nothing due",
        "اس گاہک کے ذمے کوئی رقم باقی نہیں ہے",
    ),
    "DRAFT_ALREADY_OPEN": (
        "A draft for this customer is already open",
        "اس گاہک کا مسودہ پہلے سے کھلا ہوا ہے",
    ),
    "INVALID_LANGUAGE": ("The language is not supported", "زبان درست نہیں ہے"),
    "INVALID_REQUEST": ("The request is not valid", "درخواست درست نہیں ہے"),
    "INVALID_STATUS": (
        "Status must be draft, approved or discarded",
        "حالت draft، approved یا discarded میں سے ہونی چاہیے",
    ),
    "REMINDER_NOT_FOUND": ("Reminder not found", "یاد دہانی نہیں ملی"),
    "REMINDER_NOT_DRAFT": (
        "Only a draft can be changed",
        "صرف مسودے میں تبدیلی ہو سکتی ہے",
    ),
    "REMINDER_STALE": (
        "The balance changed after this draft was made. Discard it and make a new draft",
        "یہ مسودہ بننے کے بعد حساب بدل گیا ہے۔ اسے رد کر کے نیا مسودہ بنائیں",
    ),
    "MESSAGE_TEXT_INVALID": (
        "The message must be 1 to 1,000 characters",
        "پیغام 1 سے 1,000 حروف کا ہونا چاہیے",
    ),
    "PROOF_NOT_AVAILABLE": (
        "No proof image is available for this reminder",
        "اس یاد دہانی کے لیے ثبوت کی تصویر موجود نہیں ہے",
    ),
    "QUERY_TEXT_INVALID": (
        "The question must be 1 to 500 characters",
        "سوال 1 سے 500 حروف کا ہونا چاہیے",
    ),
    "UNSUPPORTED_MEDIA_TYPE": (
        "Send the question as JSON text, not audio",
        "سوال متن کی صورت میں بھیجیں، آڈیو نہیں",
    ),
}


def test_spec_defines_fourteen_codes() -> None:
    assert len(SPEC_CODES) == 14


@pytest.mark.parametrize("name", sorted(SPEC_CODES))
def test_code_is_upper_snake_and_in_enum(name: str) -> None:
    assert re.fullmatch(r"[A-Z]+(_[A-Z]+)*", name)
    assert ErrorCode(name) in CATALOG


@pytest.mark.parametrize("name", sorted(SPEC_CODES))
def test_urdu_text_non_empty_and_in_urdu_script(name: str) -> None:
    ur = CATALOG[ErrorCode(name)].ur
    assert ur.strip()
    assert _URDU_CHAR.search(ur)


@pytest.mark.parametrize("name", sorted(SPEC_CODES))
def test_texts_match_design_table(name: str) -> None:
    message = CATALOG[ErrorCode(name)]
    assert (message.en, message.ur) == SPEC_CODES[name]


def test_catalog_keys_still_equal_error_codes() -> None:
    assert set(CATALOG) == set(ErrorCode)


def test_reminder_stale_carries_current_balance() -> None:
    exc = page_error(409, ErrorCode.REMINDER_STALE, extra={"balance_paisa": 125000})
    detail = exc.detail
    assert detail["error_code"] == "REMINDER_STALE"
    assert detail["balance_paisa"] == 125000
    assert detail["message"] == SPEC_CODES["REMINDER_STALE"][0]
    assert detail["message_ur"] == SPEC_CODES["REMINDER_STALE"][1]


def test_draft_already_open_carries_reminder_id() -> None:
    exc = page_error(409, ErrorCode.DRAFT_ALREADY_OPEN, extra={"reminder_id": "r1"})
    detail = exc.detail
    assert detail["error_code"] == "DRAFT_ALREADY_OPEN"
    assert detail["reminder_id"] == "r1"
    assert detail["message_ur"] == SPEC_CODES["DRAFT_ALREADY_OPEN"][1]
