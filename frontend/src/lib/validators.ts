import { MAX_PHOTO_MB } from "../i18n/errorCatalog";
import { fromUrduDigits } from "./digits";
import { codePointLength, type Invalid } from "./validationMessage";

export type { Invalid, ValidationMessage } from "./validationMessage";

export const MAX_DATE_CHARS = 50;
export const MIN_YEAR = 1900;
export const MAX_YEAR = 2100;
export const MIN_PAGE_NUMBER = 1;
export const MAX_PAGE_NUMBER = 9999;
export const MAX_PHOTO_BYTES = 10_485_760;
export const PHOTO_TYPES = ["image/jpeg", "image/png", "image/webp"] as const;
export const MAX_CUSTOMER_NAME_CHARS = 100;
export const MAX_SHOP_NAME_CHARS = 100;

/** `value` is what the request builder sends. */
export type Valid<T> = { ok: true; value: T };

/**
 * Date edit text (Requirements 7.9, 7.11): 1 to 50 characters, sent to the
 * Backend exactly as typed so that its parser decides.
 */
export function validateDateInput(text: string): Valid<string> | Invalid<"empty" | "too_long"> {
  const length = codePointLength(text);
  if (length === 0) return { ok: false, reason: "empty", message: { key: "validation.dateEmpty" } };
  if (length > MAX_DATE_CHARS) {
    return { ok: false, reason: "too_long", message: { key: "validation.dateTooLong", params: { max: MAX_DATE_CHARS } } };
  }
  return { ok: true, value: text };
}

function digitsToInt(digits: string): number {
  let n = 0;
  for (let i = 0; i < digits.length; i += 1) n = n * 10 + (digits.charCodeAt(i) - 48);
  return n;
}

/** Blank gives `undefined` (field not sent); digits must match `pattern` and fall in range. */
function optionalWholeNumber(text: string, pattern: RegExp, min: number, max: number): number | undefined | null {
  const plain = fromUrduDigits(text).trim();
  if (plain === "") return undefined;
  if (!pattern.test(plain)) return null;
  const n = digitsToInt(plain);
  return n >= min && n <= max ? n : null;
}

/** Optional year, a four-digit whole number from 1900 to 2100 (Requirements 8.3, 15.3). */
export function validateYear(text: string): Valid<number | undefined> | Invalid<"range"> {
  const value = optionalWholeNumber(text, /^[0-9]{4}$/, MIN_YEAR, MAX_YEAR);
  if (value === null) {
    return { ok: false, reason: "range", message: { key: "validation.yearRange", params: { min: MIN_YEAR, max: MAX_YEAR } } };
  }
  return { ok: true, value };
}

/** Optional page number, a whole number from 1 to 9999 (Requirement 8.3). */
export function validatePageNumber(text: string): Valid<number | undefined> | Invalid<"range"> {
  const value = optionalWholeNumber(text, /^[0-9]+$/, MIN_PAGE_NUMBER, MAX_PAGE_NUMBER);
  if (value === null) {
    return {
      ok: false,
      reason: "range",
      message: { key: "validation.pageNumberRange", params: { min: MIN_PAGE_NUMBER, max: MAX_PAGE_NUMBER } },
    };
  }
  return { ok: true, value };
}

export type PhotoErrorCode = "IMAGE_EMPTY" | "IMAGE_TOO_LARGE" | "IMAGE_UNSUPPORTED_FORMAT";
export type PhotoCheck = { ok: true } | { ok: false; code: PhotoErrorCode; params?: { max_mb: number } };

/** Photo checks before any upload (Requirement 8.6); the code selects the Error_Screen. */
export function validatePhoto(file: { size: number; type: string }): PhotoCheck {
  if (file.size === 0) return { ok: false, code: "IMAGE_EMPTY" };
  if (file.size > MAX_PHOTO_BYTES) return { ok: false, code: "IMAGE_TOO_LARGE", params: { max_mb: MAX_PHOTO_MB } };
  if (!(PHOTO_TYPES as readonly string[]).includes(file.type)) return { ok: false, code: "IMAGE_UNSUPPORTED_FORMAT" };
  return { ok: true };
}

/** Add and rename: the trimmed name has 1 to 100 characters and is what is sent (Requirements 12.6, 12.15). */
export function validateCustomerName(text: string): Valid<string> | Invalid<"empty" | "too_long"> {
  const name = text.trim();
  const length = codePointLength(name);
  if (length === 0 || length > MAX_CUSTOMER_NAME_CHARS) {
    return {
      ok: false,
      reason: length === 0 ? "empty" : "too_long",
      message: { key: "validation.customerName", params: { max: MAX_CUSTOMER_NAME_CHARS } },
    };
  }
  return { ok: true, value: name };
}

/**
 * Optional shop name, 0 to 100 characters (Requirement 13.5). Blank gives
 * `undefined` so the field is not sent; typed text is sent unchanged.
 */
export function validateShopName(text: string): Valid<string | undefined> | Invalid<"too_long"> {
  if (codePointLength(text) > MAX_SHOP_NAME_CHARS) {
    return { ok: false, reason: "too_long", message: { key: "validation.shopNameTooLong", params: { max: MAX_SHOP_NAME_CHARS } } };
  }
  return { ok: true, value: text.trim() === "" ? undefined : text };
}
