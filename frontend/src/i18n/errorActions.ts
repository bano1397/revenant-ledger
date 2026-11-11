import type { ApiErrorFields } from "../api/errors";
import type { RouteName } from "../routes";

/**
 * Error actions (Requirements 3.9 to 3.25): the buttons an Error_Screen
 * offers for one Api_Error. Pure mapping; the screen performs the action
 * only when the shopkeeper presses its button.
 */
export type ErrorAction =
  | { kind: "read_again"; pageId: string }
  | { kind: "new_photo"; variant: "any" | "half_page" }
  | { kind: "open_page"; pageId: string }
  | { kind: "upload_duplicate" }
  | { kind: "check_again" }
  | { kind: "open_review"; pageId?: string }
  | { kind: "discard_and_redraft" }
  | { kind: "open_draft"; reminderId: string }
  | { kind: "retry" }
  | { kind: "back" }
  | { kind: "reject_row" }
  | { kind: "ack_total_mismatch" };

export type ErrorActionKind = ErrorAction["kind"];

/** The screen that shows the error. */
export type Screen = RouteName;

export type ActionInput = Pick<ApiErrorFields, "error_code"> &
  Partial<Pick<ApiErrorFields, "http_status" | "page_id" | "reminder_id" | "retry_after_seconds">>;

/** Reader codes with a countdown when `retry_after_seconds` is given (Requirement 3.9). */
export const READER_WAIT_CODES = ["READER_BUSY", "READER_RATE_LIMITED", "READER_TIMEOUT", "READER_UNREACHABLE"] as const;
/** Reader codes without a countdown (Requirement 3.11). */
export const READER_RETRY_CODES = ["READER_MODEL_UNAVAILABLE", "READER_INVALID_RESPONSE", "READER_NOT_CONFIGURED"] as const;
/** The seven reader codes that offer "read again" when a `page_id` is known. */
export const READ_AGAIN_CODES: ReadonlySet<string> = new Set([...READER_WAIT_CODES, ...READER_RETRY_CODES]);

const IMAGE_CODES = new Set(["IMAGE_TOO_LARGE", "IMAGE_EMPTY", "IMAGE_UNSUPPORTED_FORMAT", "IMAGE_UNDECODABLE"]);
const BLOCKED_REMINDER_CODES = new Set(["CUSTOMER_DO_NOT_REMIND", "NO_BALANCE_DUE", "REMINDER_NOT_DRAFT", "PROOF_NOT_AVAILABLE"]);
const RETRY_CODES = new Set([
  "NETWORK_ERROR", "HTTP_ERROR", "INTERNAL_ERROR", "INTERNAL_SERVER_ERROR", "NOT_IMPLEMENTED", "BAD_GATEWAY",
  "SERVICE_UNAVAILABLE", "GATEWAY_TIMEOUT", "TOO_MANY_REQUESTS", "INVALID_PAGINATION", "INVALID_REQUEST",
  "BAD_REQUEST", "METHOD_NOT_ALLOWED", "NOT_ACCEPTABLE",
]);
/** State changed on the server: reload to see it. */
const RELOAD_CODES = new Set([
  "PAGE_READ_IN_PROGRESS", "IMPORT_IN_PROGRESS", "REPORT_NOT_AVAILABLE", "READ_INTERRUPTED", "CONFLICT",
  "ROW_ALREADY_CONFIRMED", "ROW_ALREADY_REJECTED", "ROW_NOT_REJECTED", "ALREADY_CONFIRMED", "ALREADY_PROPOSED",
  "MERGE_SOURCE_MISMATCH",
]);
/** Input the shopkeeper corrects on the same screen: the text is shown next to the field, no button. */
const FIX_INPUT_CODES = new Set([
  "INVALID_YEAR", "INVALID_PAGE_NUMBER", "MISSING_REQUIRED_FIELD", "INVALID_AMOUNT", "FLOAT_MONEY_VALUE",
  "INVALID_DATE_FORMAT", "INVALID_ENTRY_TYPE", "VALIDATION_ERROR", "NO_FIELDS_TO_UPDATE", "ROW_INCOMPLETE",
  "ALIAS_ALREADY_EXISTS", "INVALID_PHONE", "INVALID_LANGUAGE", "INVALID_STATUS", "MESSAGE_TEXT_INVALID",
  "QUERY_TEXT_INVALID", "INVALID_MONTH_FORMAT", "SELF_MERGE", "NON_ZERO_BALANCE", "MANUAL_UNCONFIRM",
  "TOO_MANY_PAGES", "IMPORT_TOO_LARGE", "UNPROCESSABLE_ENTITY", "UNPROCESSABLE_CONTENT",
  "REQUEST_ENTITY_TOO_LARGE", "CONTENT_TOO_LARGE",
]);
const PHOTO_CODES = new Set(["PAGE_IMAGE_MISSING", "NO_VALID_PAGES", "UNSUPPORTED_MEDIA_TYPE"]);

const hasText = (v: string | undefined): v is string => typeof v === "string" && v !== "";

function readerActions(err: ActionInput): ErrorAction[] {
  // Without a page_id the photo was never stored: "try again" uploads it again (Requirement 8.15).
  return hasText(err.page_id) ? [{ kind: "read_again", pageId: err.page_id }] : [{ kind: "retry" }];
}

function specificActions(err: ActionInput): ErrorAction[] | undefined {
  const code = err.error_code;
  if (READ_AGAIN_CODES.has(code)) return readerActions(err);
  if (code === "READER_TOO_MANY_ROWS") return [{ kind: "new_photo", variant: "half_page" }];
  if (code === "PAGE_ALREADY_UPLOADED") {
    return hasText(err.page_id)
      ? [{ kind: "open_page", pageId: err.page_id }, { kind: "upload_duplicate" }]
      : [{ kind: "upload_duplicate" }, { kind: "new_photo", variant: "any" }];
  }
  if (code === "PAGE_ALREADY_READ") {
    return [hasText(err.page_id) ? { kind: "open_review", pageId: err.page_id } : { kind: "open_review" }];
  }
  if (code === "DUPLICATE_ENTRY") return [{ kind: "reject_row" }];
  if (code === "REMINDER_STALE") return [{ kind: "discard_and_redraft" }];
  if (code === "DRAFT_ALREADY_OPEN") {
    return hasText(err.reminder_id) ? [{ kind: "open_draft", reminderId: err.reminder_id }] : [{ kind: "back" }];
  }
  if (code === "TOTAL_MISMATCH_UNACKNOWLEDGED") return [{ kind: "ack_total_mismatch" }];
  return undefined;
}

/**
 * The actions for `err`. Unknown codes get "try again" (Requirement 3.5).
 * `ctx.screen` is accepted for callers that need it later; the mapping
 * does not depend on it today.
 */
export function actionsFor(err: ActionInput, _ctx: { screen: Screen }): ErrorAction[] {
  const specific = specificActions(err);
  if (specific !== undefined) return specific;
  const code = err.error_code;
  if (IMAGE_CODES.has(code) || PHOTO_CODES.has(code)) return [{ kind: "new_photo", variant: "any" }];
  if (RELOAD_CODES.has(code)) return [{ kind: "check_again" }];
  if (BLOCKED_REMINDER_CODES.has(code)) return [{ kind: "back" }];
  if (RETRY_CODES.has(code)) return [{ kind: "retry" }];
  if (FIX_INPUT_CODES.has(code)) return [];
  if (code.endsWith("NOT_FOUND") || code === "GONE") return [{ kind: "back" }];
  return [{ kind: "retry" }];
}

export const MAX_COUNTDOWN_SECONDS = 3600;

/** The countdown start in whole seconds: `retry_after_seconds` when it is 1 to 3600, else undefined (Requirement 3.9). */
export function countdownStart(err: Pick<ApiErrorFields, "retry_after_seconds">): number | undefined {
  const v = err.retry_after_seconds;
  return Number.isInteger(v) && v !== undefined && v >= 1 && v <= MAX_COUNTDOWN_SECONDS ? v : undefined;
}
