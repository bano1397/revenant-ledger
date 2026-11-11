import type { ApiErrorFields } from "../api/errors";
import type { IconName } from "../components/Icon";
import { localiseDigits, type DigitOptions } from "../lib/digits";
import { describeBalance, rupeeText } from "../lib/money";
import type { Language } from "./language";
import { renderTemplate, type TemplateParams } from "./template";

/**
 * Error_Catalog (Requirement 3.1 to 3.7): every known `error_code` maps to an
 * icon and a Frontend-written text in each Language. Texts never contain a
 * raw code. Optional clauses `[[ ... {name} ... ]]` are dropped when the
 * value is absent, so no `{...}` token is ever shown.
 */
export type CatalogGroup = "error" | "notice" | "skip";

export interface CatalogEntry {
  icon: IconName;
  group: CatalogGroup;
  text: Record<Language, string>;
}

/** Every `ErrorCode` error member of `backend/app/services/messages.py` (Requirement 3.1). */
export const BACKEND_ERROR_CODES = [
  "PAGE_NOT_FOUND", "ROW_NOT_FOUND", "PAGE_IMAGE_MISSING", "PAGE_ALREADY_UPLOADED", "PAGE_ALREADY_READ",
  "PAGE_READ_IN_PROGRESS", "INVALID_YEAR", "INVALID_PAGE_NUMBER", "MISSING_REQUIRED_FIELD", "IMAGE_EMPTY",
  "IMAGE_TOO_LARGE", "IMAGE_UNSUPPORTED_FORMAT", "IMAGE_UNDECODABLE", "READER_BUSY", "READER_RATE_LIMITED",
  "READER_TIMEOUT", "READER_MODEL_UNAVAILABLE", "READER_UNREACHABLE", "READER_INVALID_RESPONSE",
  "READER_TOO_MANY_ROWS", "READER_NOT_CONFIGURED", "INVALID_AMOUNT", "FLOAT_MONEY_VALUE", "INVALID_DATE_FORMAT",
  "INVALID_ENTRY_TYPE", "VALIDATION_ERROR", "NO_FIELDS_TO_UPDATE", "ROW_ALREADY_CONFIRMED", "ROW_ALREADY_REJECTED",
  "ROW_NOT_REJECTED", "ROW_INCOMPLETE", "DUPLICATE_ENTRY", "CUSTOMER_NOT_FOUND", "ALIAS_ALREADY_EXISTS",
  "TOTAL_MISMATCH_UNACKNOWLEDGED", "TOO_MANY_PAGES", "IMPORT_TOO_LARGE", "NO_VALID_PAGES", "IMPORT_NOT_FOUND",
  "IMPORT_IN_PROGRESS", "REPORT_NOT_AVAILABLE", "INVALID_PAGINATION", "INTERNAL_ERROR", "INVALID_PHONE",
  "CUSTOMER_DO_NOT_REMIND", "NO_BALANCE_DUE", "DRAFT_ALREADY_OPEN", "INVALID_LANGUAGE", "INVALID_REQUEST",
  "INVALID_STATUS", "REMINDER_NOT_FOUND", "REMINDER_NOT_DRAFT", "REMINDER_STALE", "MESSAGE_TEXT_INVALID",
  "PROOF_NOT_AVAILABLE", "QUERY_TEXT_INVALID", "UNSUPPORTED_MEDIA_TYPE",
] as const;

/** Ledger-core and router codes outside `ErrorCode` (Requirement 3.2). */
export const LEDGER_CORE_CODES = [
  "ENTRY_NOT_FOUND", "ALREADY_CONFIRMED", "ALREADY_PROPOSED", "MANUAL_UNCONFIRM", "NON_ZERO_BALANCE",
  "MERGE_SOURCE_MISMATCH", "SELF_MERGE", "INVALID_MONTH_FORMAT", "ALIAS_NOT_FOUND",
] as const;

/**
 * `HTTPStatus` names the Backend handler emits for unstructured errors.
 * Python 3.13+ renamed 413 and 422, so both spellings are listed.
 */
export const HTTP_STATUS_CODES = [
  "BAD_REQUEST", "NOT_FOUND", "METHOD_NOT_ALLOWED", "NOT_ACCEPTABLE", "CONFLICT", "GONE",
  "REQUEST_ENTITY_TOO_LARGE", "CONTENT_TOO_LARGE", "UNPROCESSABLE_ENTITY", "UNPROCESSABLE_CONTENT",
  "TOO_MANY_REQUESTS", "INTERNAL_SERVER_ERROR", "NOT_IMPLEMENTED", "BAD_GATEWAY", "SERVICE_UNAVAILABLE",
  "GATEWAY_TIMEOUT",
] as const;

export const CLIENT_CODES = ["NETWORK_ERROR", "HTTP_ERROR"] as const;

/** Notice and skip codes: at most 120 characters per Language (Requirement 3.3). */
export const NOTICE_AND_SKIP_CODES = [
  "CORRECTION_LOG_FAILED", "CUSTOMER_UNRESOLVED", "UNCLEAR_FIELD", "LOW_CONFIDENCE", "READ_INTERRUPTED",
] as const;

/** Codes whose text is 1 to 200 characters per Language (Requirements 3.1, 3.2, 3.4). */
export const REQUIRED_ERROR_CODES: readonly string[] = [
  ...BACKEND_ERROR_CODES, ...LEDGER_CORE_CODES, ...HTTP_STATUS_CODES, ...CLIENT_CODES,
];

export const MAX_ERROR_TEXT = 200;
export const MAX_NOTICE_TEXT = 120;
/** The page photo size limit of Requirement 8.6, used when the error carries no `max_mb`. */
export const MAX_PHOTO_MB = 10;

type Texts = Record<Language, string>;
const t = (en: string, roman: string, ur: string): Texts => ({ en, roman, ur });
const e = (icon: IconName, text: Texts): CatalogEntry => ({ icon, group: "error", text });

const PHOTO_SAFE = { en: "Your photo is safe.", roman: "Aap ki tasveer mehfooz hai.", ur: "آپ کی تصویر محفوظ ہے۔" };
const reader = (en: string, roman: string, ur: string, icon: IconName = "lantern"): CatalogEntry =>
  e(icon, t(
    `${en} ${PHOTO_SAFE.en} Please read it again.`,
    `${roman} ${PHOTO_SAFE.roman} Dobara parhwaein.`,
    `${ur} ${PHOTO_SAFE.ur} دوبارہ پڑھوائیں۔`,
  ));

const SERVER_PROBLEM = t(
  "The server had a problem. Please try again.",
  "Server mein koi masla hua. Dobara koshish karein.",
  "سرور میں کوئی مسئلہ ہوا۔ براہِ کرم دوبارہ کوشش کریں۔",
);
const REQUEST_FAILED = t(
  "This request could not be completed. Please try again.",
  "Yeh darkhwast poori nahin ho saki. Dobara koshish karein.",
  "یہ درخواست پوری نہیں ہو سکی۔ براہِ کرم دوبارہ کوشش کریں۔",
);
const NOT_FOUND = t(
  "What you asked for could not be found.",
  "Jo aap ne manga woh nahin mila.",
  "جو آپ نے مانگا وہ نہیں ملا۔",
);
const TOO_LARGE = t(
  "This file is too large to send. Please choose a smaller one.",
  "Yeh file bhejne ke liye bohat bari hai. Chhoti file chunein.",
  "یہ فائل بھیجنے کے لیے بہت بڑی ہے۔ براہِ کرم چھوٹی فائل چنیں۔",
);
const UNPROCESSABLE = t(
  "Some information is not right. Please check it and try again.",
  "Kuch maloomat durust nahin. Dekh kar dobara koshish karein.",
  "کچھ معلومات درست نہیں۔ براہِ کرم دیکھ کر دوبارہ کوشش کریں۔",
);

export const ERROR_CATALOG: Readonly<Record<string, CatalogEntry>> = {
  // Pages and photos
  PAGE_NOT_FOUND: e("ghost", t(
    "This page could not be found. It may have been removed.",
    "Yeh safha nahin mila. Shayad ise hata diya gaya hai.",
    "یہ صفحہ نہیں ملا۔ شاید اسے ہٹا دیا گیا ہے۔",
  )),
  ROW_NOT_FOUND: e("ghost", t(
    "This line could not be found. Please open the page again.",
    "Yeh satar nahin mili. Safha dobara kholein.",
    "یہ سطر نہیں ملی۔ براہِ کرم صفحہ دوبارہ کھولیں۔",
  )),
  PAGE_IMAGE_MISSING: e("camera", t(
    "The photo of this page is missing on the server. Please take the photo again.",
    "Is safhay ki tasveer server par mojood nahin. Tasveer dobara lein.",
    "اس صفحے کی تصویر سرور پر موجود نہیں۔ براہِ کرم تصویر دوبارہ لیں۔",
  )),
  PAGE_ALREADY_UPLOADED: e("info", t(
    "This photo was already uploaded. You can open that page, or upload it again as a new page.",
    "Yeh tasveer pehle hi upload ho chuki hai. Woh safha kholein, ya ise naye safhay ke taur par dobara upload karein.",
    "یہ تصویر پہلے ہی اپ لوڈ ہو چکی ہے۔ وہ صفحہ کھولیں، یا اسے نئے صفحے کے طور پر دوبارہ اپ لوڈ کریں۔",
  )),
  PAGE_ALREADY_READ: e("info", t(
    "This page has already been read. Open the review to check its lines.",
    "Yeh safha pehle hi parha ja chuka hai. Satrein dekhne ke liye jaanch ka safha kholein.",
    "یہ صفحہ پہلے ہی پڑھا جا چکا ہے۔ سطریں دیکھنے کے لیے جانچ کا صفحہ کھولیں۔",
  )),
  PAGE_READ_IN_PROGRESS: e("clock", t(
    "This page is still being read. Please check again in a moment.",
    "Yeh safha abhi parha ja raha hai. Thori dair baad dobara dekhein.",
    "یہ صفحہ ابھی پڑھا جا رہا ہے۔ تھوڑی دیر بعد دوبارہ دیکھیں۔",
  )),
  INVALID_YEAR: e("alert", t(
    "Please enter a year from 1900 to 2100.",
    "Saal 1900 se 2100 ke darmiyan likhein.",
    "براہِ کرم 1900 سے 2100 کے درمیان سال لکھیں۔",
  )),
  INVALID_PAGE_NUMBER: e("alert", t(
    "Please enter a page number of 1 or more.",
    "Safha number 1 ya us se zyada likhein.",
    "براہِ کرم 1 یا اس سے بڑا صفحہ نمبر لکھیں۔",
  )),
  MISSING_REQUIRED_FIELD: e("alert", t(
    "Something needed is missing. Please fill in every box and try again.",
    "Koi zaroori cheez reh gayi hai. Har khana bhar kar dobara koshish karein.",
    "کوئی ضروری چیز رہ گئی ہے۔ ہر خانہ بھر کر دوبارہ کوشش کریں۔",
  )),
  IMAGE_EMPTY: e("camera", t(
    "This photo file is empty. Please take another photo.",
    "Yeh tasveer khaali hai. Doosri tasveer lein.",
    "یہ تصویر خالی ہے۔ براہِ کرم دوسری تصویر لیں۔",
  )),
  IMAGE_TOO_LARGE: e("camera", t(
    "This photo is too large[[ (more than {max_mb} MB)]]. Please take another photo.",
    "Yeh tasveer bohat bari hai[[ ({max_mb} MB se zyada)]]. Doosri tasveer lein.",
    "یہ تصویر بہت بڑی ہے[[ ({max_mb} ایم بی سے زیادہ)]]۔ براہِ کرم دوسری تصویر لیں۔",
  )),
  IMAGE_UNSUPPORTED_FORMAT: e("camera", t(
    "This file type cannot be read. Please use a JPEG, PNG or WebP photo.",
    "Yeh file parhi nahin ja sakti. JPEG, PNG ya WebP tasveer istemal karein.",
    "یہ فائل پڑھی نہیں جا سکتی۔ براہِ کرم JPEG، PNG یا WebP تصویر استعمال کریں۔",
  )),
  IMAGE_UNDECODABLE: e("camera", t(
    "This photo could not be opened. It may be damaged. Please take another photo.",
    "Yeh tasveer khul nahin saki. Shayad kharab hai. Doosri tasveer lein.",
    "یہ تصویر کھل نہیں سکی، شاید خراب ہے۔ براہِ کرم دوسری تصویر لیں۔",
  )),

  // Page reader (the photo is always kept)
  READER_BUSY: reader(
    "The page reader is busy right now.",
    "Safha parhne wali service abhi masroof hai.",
    "صفحہ پڑھنے والی سروس ابھی مصروف ہے۔",
    "clock",
  ),
  READER_RATE_LIMITED: reader(
    "Too many pages were read in a short time. Please wait a little.",
    "Thore waqt mein bohat se safhay parhe gaye. Thora intezar karein.",
    "تھوڑے وقت میں بہت سے صفحے پڑھے گئے۔ تھوڑا انتظار کریں۔",
    "clock",
  ),
  READER_TIMEOUT: reader(
    "Reading this page took too long.",
    "Is safhay ko parhne mein bohat dair lagi.",
    "اس صفحے کو پڑھنے میں بہت دیر لگی۔",
    "clock",
  ),
  READER_UNREACHABLE: reader(
    "The page reader could not be reached.",
    "Safha parhne wali service tak rabta nahin ho saka.",
    "صفحہ پڑھنے والی سروس سے رابطہ نہیں ہو سکا۔",
  ),
  READER_MODEL_UNAVAILABLE: reader(
    "The page reader is not available right now.",
    "Safha parhne wali service abhi dastyab nahin.",
    "صفحہ پڑھنے والی سروس ابھی دستیاب نہیں۔",
  ),
  READER_INVALID_RESPONSE: reader(
    "The page reader gave an answer we could not use.",
    "Safha parhne wali service ka jawab samajh nahin aaya.",
    "صفحہ پڑھنے والی سروس کا جواب سمجھ نہیں آیا۔",
  ),
  READER_NOT_CONFIGURED: reader(
    "The page reader is not set up on the server yet.",
    "Server par safha parhne wali service abhi tayyar nahin.",
    "سرور پر صفحہ پڑھنے والی سروس ابھی تیار نہیں۔",
  ),
  READER_TOO_MANY_ROWS: e("camera", t(
    `This page has too many lines to read at once. ${PHOTO_SAFE.en} Please take a new photo of half the page.`,
    `Is safhay par ek baar mein parhne ke liye bohat zyada satrein hain. ${PHOTO_SAFE.roman} Aadhay safhay ki nayi tasveer lein.`,
    `اس صفحے پر ایک بار میں پڑھنے کے لیے بہت زیادہ سطریں ہیں۔ ${PHOTO_SAFE.ur} آدھے صفحے کی نئی تصویر لیں۔`,
  )),

  // Entry values and lines
  INVALID_AMOUNT: e("alert", t(
    "Please enter an amount of more than zero rupees.",
    "Raqam zero se zyada likhein.",
    "براہِ کرم صفر سے زیادہ رقم لکھیں۔",
  )),
  FLOAT_MONEY_VALUE: e("alert", t(
    "The amount could not be saved exactly. Please enter it with at most two digits after the point.",
    "Raqam theek se save nahin ho saki. Point ke baad zyada se zyada do hindsay likhein.",
    "رقم ٹھیک سے محفوظ نہیں ہو سکی۔ اعشاریہ کے بعد زیادہ سے زیادہ دو ہندسے لکھیں۔",
  )),
  INVALID_DATE_FORMAT: e("alert", t(
    "This date could not be understood. Please choose the date again.",
    "Yeh tareekh samajh nahin aayi. Tareekh dobara chunein.",
    "یہ تاریخ سمجھ نہیں آئی۔ براہِ کرم تاریخ دوبارہ چنیں۔",
  )),
  INVALID_ENTRY_TYPE: e("alert", t(
    "Please choose whether this is credit given (udhaar) or payment received (jama).",
    "Chunein ke yeh udhaar hai ya jama.",
    "براہِ کرم چنیں کہ یہ ادھار ہے یا جمع۔",
  )),
  VALIDATION_ERROR: e("alert", UNPROCESSABLE),
  NO_FIELDS_TO_UPDATE: e("info", t(
    "Nothing was changed, so there is nothing to save.",
    "Kuch badla nahin, is liye save karne ko kuch nahin.",
    "کچھ بھی تبدیل نہیں ہوا، اس لیے محفوظ کرنے کو کچھ نہیں۔",
  )),
  ROW_ALREADY_CONFIRMED: e("info", t(
    "This line is already saved in the ledger.",
    "Yeh satar pehle hi khaate mein mehfooz hai.",
    "یہ سطر پہلے ہی کھاتے میں محفوظ ہے۔",
  )),
  ROW_ALREADY_REJECTED: e("info", t(
    "This line was already set aside.",
    "Yeh satar pehle hi alag rakh di gayi hai.",
    "یہ سطر پہلے ہی الگ رکھ دی گئی ہے۔",
  )),
  ROW_NOT_REJECTED: e("info", t(
    "This line was not set aside, so there is nothing to bring back.",
    "Yeh satar alag nahin rakhi gayi thi, is liye wapas laane ko kuch nahin.",
    "یہ سطر الگ نہیں رکھی گئی تھی، اس لیے واپس لانے کو کچھ نہیں۔",
  )),
  ROW_INCOMPLETE: e("lantern", t(
    "This line is not complete yet. Please fill in the marked boxes.",
    "Yeh satar abhi mukammal nahin. Nishaan lage khane bharein.",
    "یہ سطر ابھی مکمل نہیں۔ براہِ کرم نشان لگے خانے بھریں۔",
  )),
  DUPLICATE_ENTRY: e("warning", t(
    "The same entry is already in the ledger. You can reject this line.",
    "Yahi indraaj pehle se khaate mein hai. Aap yeh satar rad kar sakte hain.",
    "یہی اندراج پہلے سے کھاتے میں موجود ہے۔ آپ یہ سطر رد کر سکتے ہیں۔",
  )),
  CUSTOMER_NOT_FOUND: e("ghost", t(
    "This customer could not be found.",
    "Yeh gahak nahin mila.",
    "یہ گاہک نہیں ملا۔",
  )),
  ALIAS_ALREADY_EXISTS: e("info", t(
    "This name is already linked to a customer.",
    "Yeh naam pehle se kisi gahak se jura hua hai.",
    "یہ نام پہلے سے کسی گاہک سے جڑا ہوا ہے۔",
  )),
  TOTAL_MISMATCH_UNACKNOWLEDGED: e("warning", t(
    "The lines do not add up to the page total. Tick the box if you want to save them anyway.",
    "Satron ka jor safhay ke total ke barabar nahin. Phir bhi save karna ho to khane par nishaan lagayein.",
    "سطروں کا جوڑ صفحے کے کل کے برابر نہیں۔ پھر بھی محفوظ کرنا ہو تو خانے پر نشان لگائیں۔",
  )),

  // Old-register import and reports
  TOO_MANY_PAGES: e("alert", t(
    "Too many pages were chosen[[ (at most {max_pages} at once)]]. Please choose fewer pages.",
    "Bohat zyada safhay chune gaye[[ (ek waqt mein zyada se zyada {max_pages})]]. Kam safhay chunein.",
    "بہت زیادہ صفحے چنے گئے[[ (ایک وقت میں زیادہ سے زیادہ {max_pages})]]۔ براہِ کرم کم صفحے چنیں۔",
  )),
  IMPORT_TOO_LARGE: e("alert", t(
    "These files are too large together[[ (more than {max_mb} MB)]]. Please choose fewer files.",
    "Yeh files mil kar bohat bari hain[[ ({max_mb} MB se zyada)]]. Kam files chunein.",
    "یہ فائلیں مل کر بہت بڑی ہیں[[ ({max_mb} ایم بی سے زیادہ)]]۔ براہِ کرم کم فائلیں چنیں۔",
  )),
  NO_VALID_PAGES: e("camera", t(
    "None of the files could be used. Please choose clear JPEG, PNG or WebP photos.",
    "Koi bhi file istemal nahin ho saki. Saaf JPEG, PNG ya WebP tasveerein chunein.",
    "کوئی بھی فائل استعمال نہیں ہو سکی۔ براہِ کرم صاف JPEG، PNG یا WebP تصویریں چنیں۔",
  )),
  IMPORT_NOT_FOUND: e("ghost", t(
    "This old-register import could not be found.",
    "Purane register ki yeh import nahin mili.",
    "پرانے رجسٹر کی یہ درآمد نہیں ملی۔",
  )),
  IMPORT_IN_PROGRESS: e("clock", t(
    "This import is still running. Please check again in a moment.",
    "Yeh import abhi chal rahi hai. Thori dair baad dobara dekhein.",
    "یہ درآمد ابھی جاری ہے۔ تھوڑی دیر بعد دوبارہ دیکھیں۔",
  )),
  REPORT_NOT_AVAILABLE: e("clock", t(
    "The report is not ready yet. Please check again later.",
    "Report abhi tayyar nahin. Baad mein dobara dekhein.",
    "رپورٹ ابھی تیار نہیں۔ براہِ کرم بعد میں دوبارہ دیکھیں۔",
  )),
  INVALID_PAGINATION: e("alert", t(
    "The list could not be loaded. Please try again.",
    "Fehrist load nahin ho saki. Dobara koshish karein.",
    "فہرست نہیں کھل سکی۔ براہِ کرم دوبارہ کوشش کریں۔",
  )),
  INTERNAL_ERROR: e("ghost", SERVER_PROBLEM),

  // Reminders and questions
  INVALID_PHONE: e("alert", t(
    "This phone number does not look right. Please check it.",
    "Yeh phone number durust nahin lagta. Dobara dekh lein.",
    "یہ فون نمبر درست نہیں لگتا۔ براہِ کرم دوبارہ دیکھ لیں۔",
  )),
  CUSTOMER_DO_NOT_REMIND: e("lock", t(
    "This customer is marked \"do not remind\", so no reminder can be made.",
    "Is gahak par \"yaad na dilayein\" laga hai, is liye yaad-dihani nahin ban sakti.",
    "اس گاہک پر \"یاد نہ دلائیں\" لگا ہے، اس لیے یاد دہانی نہیں بن سکتی۔",
  )),
  NO_BALANCE_DUE: e("success", t(
    "This customer owes nothing now, so no reminder is needed.",
    "Is gahak ke zimme abhi kuch baqi nahin, is liye yaad-dihani ki zaroorat nahin.",
    "اس گاہک کے ذمے ابھی کچھ باقی نہیں، اس لیے یاد دہانی کی ضرورت نہیں۔",
  )),
  DRAFT_ALREADY_OPEN: e("info", t(
    "A reminder draft for this customer is already open. Please open that draft.",
    "Is gahak ka ek yaad-dihani draft pehle se khula hai. Woh draft kholein.",
    "اس گاہک کا یاد دہانی کا ایک مسودہ پہلے سے کھلا ہے۔ براہِ کرم وہ مسودہ کھولیں۔",
  )),
  INVALID_LANGUAGE: e("alert", t(
    "This language cannot be used here. Please choose another language.",
    "Yeh zabaan yahan istemal nahin ho sakti. Koi aur zabaan chunein.",
    "یہ زبان یہاں استعمال نہیں ہو سکتی۔ براہِ کرم کوئی اور زبان چنیں۔",
  )),
  INVALID_REQUEST: e("alert", t(
    "This request could not be understood. Please try again.",
    "Yeh darkhwast samajh nahin aayi. Dobara koshish karein.",
    "یہ درخواست سمجھ نہیں آئی۔ براہِ کرم دوبارہ کوشش کریں۔",
  )),
  INVALID_STATUS: e("alert", t(
    "This filter cannot be used. Please choose another one.",
    "Yeh filter istemal nahin ho sakta. Koi aur chunein.",
    "یہ فلٹر استعمال نہیں ہو سکتا۔ براہِ کرم کوئی اور چنیں۔",
  )),
  REMINDER_NOT_FOUND: e("ghost", t(
    "This reminder could not be found.",
    "Yeh yaad-dihani nahin mili.",
    "یہ یاد دہانی نہیں ملی۔",
  )),
  REMINDER_NOT_DRAFT: e("lock", t(
    "This reminder was already sent or discarded, so it cannot be changed.",
    "Yeh yaad-dihani pehle hi bheji ya khatam ki ja chuki hai, is liye badli nahin ja sakti.",
    "یہ یاد دہانی پہلے ہی بھیجی یا ختم کی جا چکی ہے، اس لیے بدلی نہیں جا سکتی۔",
  )),
  REMINDER_STALE: e("warning", t(
    "The balance changed after this draft was made[[; it is now {balance}]]. Please make a new draft.",
    "Yeh draft banne ke baad baqaya badal gaya[[; ab {balance} hai]]. Naya draft banayein.",
    "یہ مسودہ بننے کے بعد بقایا بدل گیا[[؛ اب {balance} ہے]]۔ براہِ کرم نیا مسودہ بنائیں۔",
  )),
  MESSAGE_TEXT_INVALID: e("alert", t(
    "The message is empty or too long. Please write a shorter message.",
    "Paigham khaali hai ya bohat lamba hai. Chhota paigham likhein.",
    "پیغام خالی ہے یا بہت لمبا ہے۔ براہِ کرم مختصر پیغام لکھیں۔",
  )),
  PROOF_NOT_AVAILABLE: e("lock", t(
    "The proof picture for this reminder is not available.",
    "Is yaad-dihani ki saboot wali tasveer dastyab nahin.",
    "اس یاد دہانی کی ثبوت والی تصویر دستیاب نہیں۔",
  )),
  QUERY_TEXT_INVALID: e("alert", t(
    "The question is empty or too long. Please ask a shorter question.",
    "Sawal khaali hai ya bohat lamba hai. Chhota sawal poochein.",
    "سوال خالی ہے یا بہت لمبا ہے۔ براہِ کرم مختصر سوال پوچھیں۔",
  )),
  UNSUPPORTED_MEDIA_TYPE: e("camera", t(
    "This kind of file cannot be sent. Please choose a photo.",
    "Is qism ki file nahin bheji ja sakti. Tasveer chunein.",
    "اس قسم کی فائل نہیں بھیجی جا سکتی۔ براہِ کرم تصویر چنیں۔",
  )),

  // Ledger-core and router codes
  ENTRY_NOT_FOUND: e("ghost", t(
    "This entry could not be found.",
    "Yeh indraaj nahin mila.",
    "یہ اندراج نہیں ملا۔",
  )),
  ALREADY_CONFIRMED: e("info", t(
    "This entry is already saved.",
    "Yeh indraaj pehle hi mehfooz hai.",
    "یہ اندراج پہلے ہی محفوظ ہے۔",
  )),
  ALREADY_PROPOSED: e("info", t(
    "This entry is already waiting for your check.",
    "Yeh indraaj pehle hi aap ki jaanch ka muntazir hai.",
    "یہ اندراج پہلے ہی آپ کی جانچ کا منتظر ہے۔",
  )),
  MANUAL_UNCONFIRM: e("lock", t(
    "An entry you wrote yourself cannot be moved back to unchecked.",
    "Aap ka khud likha indraaj wapas bina jaanch wala nahin ban sakta.",
    "آپ کا خود لکھا ہوا اندراج واپس غیر جانچا نہیں بن سکتا۔",
  )),
  NON_ZERO_BALANCE: e("lock", t(
    "This customer still has a balance, so this cannot be done yet.",
    "Is gahak ka baqaya abhi baqi hai, is liye yeh abhi nahin ho sakta.",
    "اس گاہک کا بقایا ابھی باقی ہے، اس لیے یہ ابھی نہیں ہو سکتا۔",
  )),
  MERGE_SOURCE_MISMATCH: e("alert", t(
    "These customers could not be joined. Please open the list again.",
    "Yeh gahak aapas mein milaye nahin ja sake. Fehrist dobara kholein.",
    "یہ گاہک آپس میں ملائے نہیں جا سکے۔ براہِ کرم فہرست دوبارہ کھولیں۔",
  )),
  SELF_MERGE: e("alert", t(
    "A customer cannot be joined with the same customer.",
    "Gahak ko usi gahak se milaya nahin ja sakta.",
    "گاہک کو اسی گاہک سے ملایا نہیں جا سکتا۔",
  )),
  INVALID_MONTH_FORMAT: e("alert", t(
    "This month could not be understood. Please choose it again.",
    "Yeh mahina samajh nahin aaya. Dobara chunein.",
    "یہ مہینہ سمجھ نہیں آیا۔ براہِ کرم دوبارہ چنیں۔",
  )),
  ALIAS_NOT_FOUND: e("ghost", t(
    "This other name could not be found.",
    "Yeh doosra naam nahin mila.",
    "یہ دوسرا نام نہیں ملا۔",
  )),

  // HTTP-status names for unstructured errors
  BAD_REQUEST: e("alert", REQUEST_FAILED),
  NOT_FOUND: e("ghost", NOT_FOUND),
  METHOD_NOT_ALLOWED: e("alert", REQUEST_FAILED),
  NOT_ACCEPTABLE: e("alert", REQUEST_FAILED),
  CONFLICT: e("refresh", t(
    "This changed in the meantime. Please check again.",
    "Is dauran yeh badal gaya. Dobara dekhein.",
    "اس دوران یہ بدل گیا۔ براہِ کرم دوبارہ دیکھیں۔",
  )),
  GONE: e("ghost", NOT_FOUND),
  REQUEST_ENTITY_TOO_LARGE: e("alert", TOO_LARGE),
  CONTENT_TOO_LARGE: e("alert", TOO_LARGE),
  UNPROCESSABLE_ENTITY: e("alert", UNPROCESSABLE),
  UNPROCESSABLE_CONTENT: e("alert", UNPROCESSABLE),
  TOO_MANY_REQUESTS: e("clock", t(
    "Too many requests in a short time. Please wait a little and try again.",
    "Thore waqt mein bohat si darkhwastein aayin. Thora intezar kar ke dobara koshish karein.",
    "تھوڑے وقت میں بہت سی درخواستیں آئیں۔ تھوڑا انتظار کر کے دوبارہ کوشش کریں۔",
  )),
  INTERNAL_SERVER_ERROR: e("ghost", SERVER_PROBLEM),
  NOT_IMPLEMENTED: e("ghost", SERVER_PROBLEM),
  BAD_GATEWAY: e("ghost", SERVER_PROBLEM),
  SERVICE_UNAVAILABLE: e("ghost", SERVER_PROBLEM),
  GATEWAY_TIMEOUT: e("ghost", SERVER_PROBLEM),

  // Client-side codes
  NETWORK_ERROR: e("wifi-off", t(
    "The phone cannot reach the ledger server. Nothing was lost. Please check the internet and try again.",
    "Phone khaate ke server tak nahin pohanch pa raha. Kuch zaya nahin hua. Internet dekh kar dobara koshish karein.",
    "فون کھاتے کے سرور تک نہیں پہنچ پا رہا۔ کچھ ضائع نہیں ہوا۔ انٹرنیٹ دیکھ کر دوبارہ کوشش کریں۔",
  )),
  HTTP_ERROR: e("ghost", SERVER_PROBLEM),

  // Notice (inside a 200 response)
  CORRECTION_LOG_FAILED: { icon: "info", group: "notice", text: t(
    "Your change is saved. Only the record of the correction could not be written.",
    "Aap ki tabdeeli mehfooz hai. Sirf durusti ka record nahin likha ja saka.",
    "آپ کی تبدیلی محفوظ ہے۔ صرف درستی کا ریکارڈ نہیں لکھا جا سکا۔",
  ) },

  // Skip reasons (confirm-all) and the stored read error
  CUSTOMER_UNRESOLVED: { icon: "customers", group: "skip", text: t(
    "Skipped: please choose which customer this line belongs to.",
    "Chhor di gayi: chunein ke yeh satar kis gahak ki hai.",
    "چھوڑ دی گئی: براہِ کرم چنیں کہ یہ سطر کس گاہک کی ہے۔",
  ) },
  UNCLEAR_FIELD: { icon: "lantern", group: "skip", text: t(
    "Skipped: part of this line is unclear. Please fill it in.",
    "Chhor di gayi: is satar ka kuch hissa saaf nahin. Ise bhar dein.",
    "چھوڑ دی گئی: اس سطر کا کچھ حصہ صاف نہیں۔ براہِ کرم اسے بھر دیں۔",
  ) },
  LOW_CONFIDENCE: { icon: "lantern", group: "skip", text: t(
    "Skipped: part of this line may be misread. Please check it.",
    "Chhor di gayi: is satar ka kuch hissa shayad ghalat parha gaya. Dekh lein.",
    "چھوڑ دی گئی: اس سطر کا کچھ حصہ شاید غلط پڑھا گیا۔ براہِ کرم دیکھ لیں۔",
  ) },
  READ_INTERRUPTED: { icon: "lantern", group: "skip", text: t(
    `Reading this page stopped halfway. ${PHOTO_SAFE.en} Please read it again.`,
    `Is safhay ka parhna beech mein ruk gaya. ${PHOTO_SAFE.roman} Dobara parhwaein.`,
    `اس صفحے کا پڑھنا بیچ میں رک گیا۔ ${PHOTO_SAFE.ur} دوبارہ پڑھوائیں۔`,
  ) },
};

/** The generic Error_Screen for a code that is not in the catalog (Requirement 3.5). */
export const GENERIC_ENTRY: CatalogEntry = e("ghost", t(
  "Something went wrong. Please try again.",
  "Kuch ghalat ho gaya. Dobara koshish karein.",
  "کچھ غلط ہو گیا۔ براہِ کرم دوبارہ کوشش کریں۔",
));

export function catalogEntry(code: string): CatalogEntry | undefined {
  return Object.hasOwn(ERROR_CATALOG, code) ? ERROR_CATALOG[code] : undefined;
}

export type ErrorTextData = Partial<ApiErrorFields> & { max_mb?: number; max_pages?: number };

const ADVANCE: Record<Language, (amount: string) => string> = {
  en: (a) => `${a} advance`,
  roman: (a) => `${a} advance`,
  ur: (a) => `${a} ایڈوانس`,
};

/** Rupee_Display of the balance; a negative balance is shown as an advance (Requirement 7.7). */
function balanceText(paisa: number | undefined, lang: Language, opts: DigitOptions): string | undefined {
  if (paisa === undefined || !Number.isSafeInteger(paisa)) return undefined;
  const { kind, absPaisa } = describeBalance(paisa);
  const amount = rupeeText(absPaisa, lang, opts);
  return kind === "advance" ? ADVANCE[lang](amount) : amount;
}

/**
 * The Error_Screen text for `code` in `lang`, with `{max_mb}`, `{max_pages}`
 * and `{balance}` filled from `data`. Missing values drop their clause, so the
 * result never contains `{` or `}` (Requirement 3.7). Unknown codes give the
 * generic text (Requirement 3.5).
 */
export function renderErrorText(code: string, lang: Language, data: ErrorTextData = {}, opts: DigitOptions = {}): string {
  const entry = catalogEntry(code) ?? GENERIC_ENTRY;
  const maxMb = data.max_mb ?? (code === "IMAGE_TOO_LARGE" ? MAX_PHOTO_MB : undefined);
  const params: TemplateParams = {
    max_mb: maxMb,
    max_pages: data.max_pages,
    balance: balanceText(data.balance_paisa, lang, opts),
  };
  return localiseDigits(renderTemplate(entry.text[lang], params), lang, opts);
}

/**
 * The detail line under the main text: the Backend `message_ur`, only for a
 * code that is not in the catalog while the Language is Urdu (Requirement 3.6).
 */
export function errorDetailLine(err: Pick<ApiErrorFields, "error_code" | "message_ur">, lang: Language): string | undefined {
  if (lang !== "ur" || catalogEntry(err.error_code) !== undefined) return undefined;
  const text = err.message_ur?.trim();
  return text === undefined || text === "" ? undefined : err.message_ur;
}
