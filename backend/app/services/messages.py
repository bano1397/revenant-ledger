"""Message_Catalog: every page-review error, notice, skip and stored code, in English and Urdu."""

import re
from dataclasses import dataclass
from enum import StrEnum
from typing import Any

from fastapi import HTTPException

from app.errors import app_error


class ErrorCode(StrEnum):
    """Every code page-review can emit or store."""

    PAGE_NOT_FOUND = "PAGE_NOT_FOUND"
    ROW_NOT_FOUND = "ROW_NOT_FOUND"
    PAGE_IMAGE_MISSING = "PAGE_IMAGE_MISSING"
    PAGE_ALREADY_UPLOADED = "PAGE_ALREADY_UPLOADED"
    PAGE_ALREADY_READ = "PAGE_ALREADY_READ"
    PAGE_READ_IN_PROGRESS = "PAGE_READ_IN_PROGRESS"
    INVALID_YEAR = "INVALID_YEAR"
    INVALID_PAGE_NUMBER = "INVALID_PAGE_NUMBER"
    MISSING_REQUIRED_FIELD = "MISSING_REQUIRED_FIELD"
    IMAGE_EMPTY = "IMAGE_EMPTY"
    IMAGE_TOO_LARGE = "IMAGE_TOO_LARGE"
    IMAGE_UNSUPPORTED_FORMAT = "IMAGE_UNSUPPORTED_FORMAT"
    IMAGE_UNDECODABLE = "IMAGE_UNDECODABLE"
    READER_BUSY = "READER_BUSY"
    READER_RATE_LIMITED = "READER_RATE_LIMITED"
    READER_TIMEOUT = "READER_TIMEOUT"
    READER_MODEL_UNAVAILABLE = "READER_MODEL_UNAVAILABLE"
    READER_UNREACHABLE = "READER_UNREACHABLE"
    READER_INVALID_RESPONSE = "READER_INVALID_RESPONSE"
    READER_TOO_MANY_ROWS = "READER_TOO_MANY_ROWS"
    READER_NOT_CONFIGURED = "READER_NOT_CONFIGURED"
    INVALID_AMOUNT = "INVALID_AMOUNT"
    FLOAT_MONEY_VALUE = "FLOAT_MONEY_VALUE"
    INVALID_DATE_FORMAT = "INVALID_DATE_FORMAT"
    INVALID_ENTRY_TYPE = "INVALID_ENTRY_TYPE"
    VALIDATION_ERROR = "VALIDATION_ERROR"
    NO_FIELDS_TO_UPDATE = "NO_FIELDS_TO_UPDATE"
    ROW_ALREADY_CONFIRMED = "ROW_ALREADY_CONFIRMED"
    ROW_ALREADY_REJECTED = "ROW_ALREADY_REJECTED"
    ROW_NOT_REJECTED = "ROW_NOT_REJECTED"
    ROW_INCOMPLETE = "ROW_INCOMPLETE"
    DUPLICATE_ENTRY = "DUPLICATE_ENTRY"
    CUSTOMER_NOT_FOUND = "CUSTOMER_NOT_FOUND"
    ALIAS_ALREADY_EXISTS = "ALIAS_ALREADY_EXISTS"
    TOTAL_MISMATCH_UNACKNOWLEDGED = "TOTAL_MISMATCH_UNACKNOWLEDGED"
    TOO_MANY_PAGES = "TOO_MANY_PAGES"
    IMPORT_TOO_LARGE = "IMPORT_TOO_LARGE"
    NO_VALID_PAGES = "NO_VALID_PAGES"
    IMPORT_NOT_FOUND = "IMPORT_NOT_FOUND"
    IMPORT_IN_PROGRESS = "IMPORT_IN_PROGRESS"
    REPORT_NOT_AVAILABLE = "REPORT_NOT_AVAILABLE"
    INVALID_PAGINATION = "INVALID_PAGINATION"
    INTERNAL_ERROR = "INTERNAL_ERROR"
    # reminders-and-voice
    INVALID_PHONE = "INVALID_PHONE"
    CUSTOMER_DO_NOT_REMIND = "CUSTOMER_DO_NOT_REMIND"
    NO_BALANCE_DUE = "NO_BALANCE_DUE"
    DRAFT_ALREADY_OPEN = "DRAFT_ALREADY_OPEN"
    INVALID_LANGUAGE = "INVALID_LANGUAGE"
    INVALID_REQUEST = "INVALID_REQUEST"
    INVALID_STATUS = "INVALID_STATUS"
    REMINDER_NOT_FOUND = "REMINDER_NOT_FOUND"
    REMINDER_NOT_DRAFT = "REMINDER_NOT_DRAFT"
    REMINDER_STALE = "REMINDER_STALE"
    MESSAGE_TEXT_INVALID = "MESSAGE_TEXT_INVALID"
    PROOF_NOT_AVAILABLE = "PROOF_NOT_AVAILABLE"
    QUERY_TEXT_INVALID = "QUERY_TEXT_INVALID"
    UNSUPPORTED_MEDIA_TYPE = "UNSUPPORTED_MEDIA_TYPE"
    # notice (inside a 200 response)
    CORRECTION_LOG_FAILED = "CORRECTION_LOG_FAILED"
    # skip reasons (confirm-all)
    CUSTOMER_UNRESOLVED = "CUSTOMER_UNRESOLVED"
    UNCLEAR_FIELD = "UNCLEAR_FIELD"
    LOW_CONFIDENCE = "LOW_CONFIDENCE"
    # stored as last_error_code
    READ_INTERRUPTED = "READ_INTERRUPTED"


@dataclass(frozen=True)
class Message:
    en: str
    ur: str


E = ErrorCode

# NOTE: the Urdu texts are a draft pending native review by Shehar Bano.
CATALOG: dict[ErrorCode, Message] = {
    E.PAGE_NOT_FOUND: Message("Page not found", "صفحہ نہیں ملا"),
    E.ROW_NOT_FOUND: Message("Row not found", "یہ سطر نہیں ملی"),
    E.PAGE_IMAGE_MISSING: Message(
        "The photo of this page is missing on the server",
        "اس صفحے کی تصویر سرور پر موجود نہیں ہے",
    ),
    E.PAGE_ALREADY_UPLOADED: Message(
        "This photo was already uploaded (page {page_id})",
        "یہ تصویر پہلے ہی اپ لوڈ ہو چکی ہے (صفحہ {page_id})",
    ),
    E.PAGE_ALREADY_READ: Message(
        "This page has already been read", "یہ صفحہ پہلے ہی پڑھا جا چکا ہے"
    ),
    E.PAGE_READ_IN_PROGRESS: Message(
        "This page is being read right now, please wait",
        "یہ صفحہ اس وقت پڑھا جا رہا ہے، براہ کرم انتظار کریں",
    ),
    E.INVALID_YEAR: Message(
        "Year must be a number from 1900 to 2100",
        "سال 1900 سے 2100 کے درمیان کا عدد ہونا چاہیے",
    ),
    E.INVALID_PAGE_NUMBER: Message(
        "Page number must be 1 or more", "صفحہ نمبر 1 یا اس سے زیادہ ہونا چاہیے"
    ),
    E.MISSING_REQUIRED_FIELD: Message(
        "A required field is missing", "کوئی ضروری معلومات موجود نہیں ہیں"
    ),
    E.IMAGE_EMPTY: Message("The image file is empty", "تصویر کی فائل خالی ہے"),
    E.IMAGE_TOO_LARGE: Message(
        "The image is larger than {max_mb} MB",
        "تصویر {max_mb} میگا بائٹ سے بڑی ہے",
    ),
    E.IMAGE_UNSUPPORTED_FORMAT: Message(
        "Only JPEG, PNG or WebP images are accepted",
        "صرف JPEG، PNG یا WebP تصویر قبول کی جاتی ہے",
    ),
    E.IMAGE_UNDECODABLE: Message(
        "The image could not be opened, please take another photo",
        "تصویر کھل نہیں سکی، براہ کرم دوسری تصویر لیں",
    ),
    E.READER_BUSY: Message(
        "Reader is busy, try again in a minute",
        "ریڈر مصروف ہے، ایک منٹ بعد دوبارہ کوشش کریں",
    ),
    E.READER_RATE_LIMITED: Message(
        "Reader quota reached, try again in a minute",
        "ریڈر کی حد پوری ہو گئی ہے، ایک منٹ بعد دوبارہ کوشش کریں",
    ),
    E.READER_TIMEOUT: Message(
        "Reader took too long, try again", "ریڈر نے بہت دیر لگائی، دوبارہ کوشش کریں"
    ),
    E.READER_MODEL_UNAVAILABLE: Message(
        "Reader model is not available right now",
        "ریڈر ماڈل اس وقت دستیاب نہیں ہے",
    ),
    E.READER_UNREACHABLE: Message(
        "Could not reach the reader, try again",
        "ریڈر سے رابطہ نہیں ہو سکا، دوبارہ کوشش کریں",
    ),
    E.READER_INVALID_RESPONSE: Message(
        "Reader returned an unusable answer, try again",
        "ریڈر کا جواب قابل استعمال نہیں تھا، دوبارہ کوشش کریں",
    ),
    E.READER_TOO_MANY_ROWS: Message(
        "This page has too many lines to read at once",
        "اس صفحے پر ایک بار پڑھنے کے لیے بہت زیادہ سطریں ہیں",
    ),
    E.READER_NOT_CONFIGURED: Message(
        "Reader is not set up on the server",
        "سرور پر ریڈر کی ترتیب مکمل نہیں ہے",
    ),
    E.INVALID_AMOUNT: Message(
        "Amount must be a whole number of paisa, 1 or more",
        "رقم پیسوں میں پورا عدد ہونی چاہیے اور کم از کم 1 ہو",
    ),
    E.FLOAT_MONEY_VALUE: Message(
        "Amount must be whole paisa, not a decimal",
        "رقم اعشاریہ میں نہیں بلکہ پورے پیسوں میں ہونی چاہیے",
    ),
    E.INVALID_DATE_FORMAT: Message("This is not a valid date", "یہ تاریخ درست نہیں ہے"),
    E.INVALID_ENTRY_TYPE: Message(
        "Type must be udhaar or jama", "قسم صرف ادھار یا جمع ہو سکتی ہے"
    ),
    E.VALIDATION_ERROR: Message(
        "Some of the information is not valid", "دی گئی کچھ معلومات درست نہیں ہیں"
    ),
    E.NO_FIELDS_TO_UPDATE: Message(
        "Nothing to change was sent", "تبدیل کرنے کے لیے کوئی معلومات نہیں بھیجی گئیں"
    ),
    E.ROW_ALREADY_CONFIRMED: Message(
        "This row is already confirmed", "یہ سطر پہلے ہی تصدیق ہو چکی ہے"
    ),
    E.ROW_ALREADY_REJECTED: Message("This row was rejected", "یہ سطر مسترد کی جا چکی ہے"),
    E.ROW_NOT_REJECTED: Message(
        "This row was not rejected, so it cannot be restored",
        "یہ سطر مسترد نہیں ہوئی، اس لیے بحال نہیں ہو سکتی",
    ),
    E.ROW_INCOMPLETE: Message(
        "This row is incomplete, fill in: {missing_fields}",
        "یہ سطر مکمل نہیں ہے، یہ معلومات پُر کریں: {missing_fields}",
    ),
    E.DUPLICATE_ENTRY: Message(
        "This entry already exists (entry {entry_id})",
        "یہ اندراج پہلے سے موجود ہے (اندراج {entry_id})",
    ),
    E.CUSTOMER_NOT_FOUND: Message("Customer not found", "گاہک نہیں ملا"),
    E.ALIAS_ALREADY_EXISTS: Message(
        "This alternative name already exists for the customer",
        "یہ متبادل نام اس گاہک کے لیے پہلے سے موجود ہے",
    ),
    E.TOTAL_MISMATCH_UNACKNOWLEDGED: Message(
        "The page total does not match the lines. Check the page and confirm again with acknowledgement",
        "صفحے کا کل میزان سطروں کے جمع سے نہیں ملتا۔ صفحہ جانچیں اور تسلیم کر کے دوبارہ تصدیق کریں",
    ),
    E.TOO_MANY_PAGES: Message(
        "At most {max_pages} pages can be imported at once",
        "ایک وقت میں زیادہ سے زیادہ {max_pages} صفحات درآمد ہو سکتے ہیں",
    ),
    E.IMPORT_TOO_LARGE: Message(
        "The files are larger than {max_mb} MB in total",
        "فائلوں کا کل حجم {max_mb} میگا بائٹ سے زیادہ ہے",
    ),
    E.NO_VALID_PAGES: Message(
        "None of the files could be used", "کوئی بھی فائل استعمال کے قابل نہیں تھی"
    ),
    E.IMPORT_NOT_FOUND: Message("Import not found", "یہ درآمد نہیں ملی"),
    E.IMPORT_IN_PROGRESS: Message(
        "This import is still running, please wait",
        "یہ درآمد ابھی جاری ہے، براہ کرم انتظار کریں",
    ),
    E.REPORT_NOT_AVAILABLE: Message(
        "The report for this page is not ready yet",
        "اس صفحے کی رپورٹ ابھی تیار نہیں ہے",
    ),
    E.INVALID_PAGINATION: Message(
        "The list size or start position is not valid",
        "فہرست کی تعداد یا آغاز کی جگہ درست نہیں ہے",
    ),
    E.INTERNAL_ERROR: Message(
        "Something went wrong on the server", "سرور پر کوئی خرابی پیش آ گئی ہے"
    ),
    E.INVALID_PHONE: Message("The phone number is not valid", "فون نمبر درست نہیں ہے"),
    E.CUSTOMER_DO_NOT_REMIND: Message(
        "This customer is marked do not remind",
        "اس گاہک کو یاد دہانی نہ بھیجنے کا نشان لگا ہوا ہے",
    ),
    E.NO_BALANCE_DUE: Message(
        "This customer has nothing due",
        "اس گاہک کے ذمے کوئی رقم باقی نہیں ہے",
    ),
    E.DRAFT_ALREADY_OPEN: Message(
        "A draft for this customer is already open",
        "اس گاہک کا مسودہ پہلے سے کھلا ہوا ہے",
    ),
    E.INVALID_LANGUAGE: Message("The language is not supported", "زبان درست نہیں ہے"),
    E.INVALID_REQUEST: Message("The request is not valid", "درخواست درست نہیں ہے"),
    E.INVALID_STATUS: Message(
        "Status must be draft, approved or discarded",
        "حالت draft، approved یا discarded میں سے ہونی چاہیے",
    ),
    E.REMINDER_NOT_FOUND: Message("Reminder not found", "یاد دہانی نہیں ملی"),
    E.REMINDER_NOT_DRAFT: Message(
        "Only a draft can be changed", "صرف مسودے میں تبدیلی ہو سکتی ہے"
    ),
    E.REMINDER_STALE: Message(
        "The balance changed after this draft was made. Discard it and make a new draft",
        "یہ مسودہ بننے کے بعد حساب بدل گیا ہے۔ اسے رد کر کے نیا مسودہ بنائیں",
    ),
    E.MESSAGE_TEXT_INVALID: Message(
        "The message must be 1 to 1,000 characters",
        "پیغام 1 سے 1,000 حروف کا ہونا چاہیے",
    ),
    E.PROOF_NOT_AVAILABLE: Message(
        "No proof image is available for this reminder",
        "اس یاد دہانی کے لیے ثبوت کی تصویر موجود نہیں ہے",
    ),
    E.QUERY_TEXT_INVALID: Message(
        "The question must be 1 to 500 characters",
        "سوال 1 سے 500 حروف کا ہونا چاہیے",
    ),
    E.UNSUPPORTED_MEDIA_TYPE: Message(
        "Send the question as JSON text, not audio",
        "سوال متن کی صورت میں بھیجیں، آڈیو نہیں",
    ),
    E.CORRECTION_LOG_FAILED: Message(
        "Your change was saved, but the correction record could not be written",
        "آپ کی تبدیلی محفوظ ہو گئی ہے، لیکن اصلاح کا ریکارڈ نہیں لکھا جا سکا",
    ),
    E.CUSTOMER_UNRESOLVED: Message(
        "The customer is not chosen yet", "گاہک ابھی منتخب نہیں ہوا"
    ),
    E.UNCLEAR_FIELD: Message(
        "A field on this row is unclear", "اس سطر کی کوئی معلومات واضح نہیں ہے"
    ),
    E.LOW_CONFIDENCE: Message(
        "The reader is not sure about the date, amount or type",
        "ریڈر کو تاریخ، رقم یا قسم کے بارے میں یقین نہیں ہے",
    ),
    E.READ_INTERRUPTED: Message(
        "Reading was interrupted, please read this page again",
        "پڑھائی درمیان میں رک گئی، یہ صفحہ دوبارہ پڑھوائیں",
    ),
}

_PLACEHOLDER = re.compile(r"\{(\w+)\}")


def _fill(text: str, values: dict[str, Any]) -> str:
    """Fill known `{placeholders}`; leave a placeholder untouched when no value is given."""
    return _PLACEHOLDER.sub(
        lambda m: str(values[m.group(1)]) if m.group(1) in values else m.group(0), text
    )


def render(code: ErrorCode | str, **format_values: Any) -> tuple[str, str]:
    """Return the (English, Urdu) texts for a code with placeholders filled."""
    message = CATALOG[ErrorCode(code)]
    values = dict(format_values)
    if isinstance(values.get("missing_fields"), (list, tuple)):
        values["missing_fields"] = ", ".join(values["missing_fields"])
    return _fill(message.en, values), _fill(message.ur, values)


def page_error(
    status: int,
    code: ErrorCode,
    *,
    page_id: str | None = None,
    retry_after_seconds: int | None = None,
    missing_fields: list[str] | None = None,
    headers: dict[str, str] | None = None,
    extra: dict[str, Any] | None = None,
    **format_values: Any,
) -> HTTPException:
    """Build an HTTPException with `message` (en) and `message_ur` from the catalog."""
    if page_id is not None:
        format_values.setdefault("page_id", page_id)
    if missing_fields is not None:
        format_values.setdefault("missing_fields", missing_fields)
    en, ur = render(code, **format_values)
    body: dict[str, Any] = dict(extra or {})
    body["message_ur"] = ur
    if page_id is not None:
        body["page_id"] = page_id
    if retry_after_seconds is not None:
        body["retry_after_seconds"] = retry_after_seconds
    if missing_fields is not None:
        body["missing_fields"] = list(missing_fields)
    return app_error(status, str(code), en, extra=body, headers=headers)


def notice(code: ErrorCode, **format_values: Any) -> dict[str, str]:
    """A warning entry for a 200 response: `{code, message, message_ur}`."""
    en, ur = render(code, **format_values)
    return {"code": str(code), "message": en, "message_ur": ur}
