import type { AnswerLanguage, QueryBody } from "../api/endpoints/queries";
import type { DraftBody, ReminderLanguage } from "../api/endpoints/reminders";
import type { ConfirmAllBody, CustomerActionBody, RowPatch } from "../api/endpoints/rows";
import type { Language } from "../i18n/language";
import { parseAmountInput } from "./amountInput";
import { codePointLength, type Invalid } from "./validationMessage";
import { validateCustomerName, validateDateInput, validateShopName } from "./validators";

export type { AnswerLanguage, ConfirmAllBody, CustomerActionBody, DraftBody, QueryBody, ReminderLanguage, RowPatch };

/** Backend limits, measured in code points like Python `len` (F9). */
export const MAX_MESSAGE_CHARS = 1000;
export const MAX_QUERY_CHARS = 500;

// ------------------------------------------------------------------ row edit

/**
 * PATCH body with exactly one key, the edited field (Requirement 10.11).
 * Money must already be integer paisa; anything else is a programming error.
 */
export function buildRowPatch<K extends keyof RowPatch>(field: K, value: RowPatch[K]): Pick<RowPatch, K> {
  if (field === "amount_paisa" && !Number.isSafeInteger(value)) {
    throw new RangeError("amount_paisa must be an integer number of paisa");
  }
  return { [field]: value } as Pick<RowPatch, K>;
}

export type TextRowField = "date" | "customer" | "item" | "amount_paisa";

/**
 * Edit-field text -> one-field PATCH. Amounts go through `parseAmountInput`,
 * dates through `validateDateInput`; customer and item text pass unchanged.
 */
export function rowPatchFromInput(
  field: TextRowField,
  text: string,
): { ok: true; patch: RowPatch } | Invalid<string> {
  if (field === "amount_paisa") {
    const amount = parseAmountInput(text);
    return amount.ok ? { ok: true, patch: buildRowPatch("amount_paisa", amount.paisa) } : amount;
  }
  if (field === "date") {
    const date = validateDateInput(text);
    return date.ok ? { ok: true, patch: buildRowPatch("date", date.value) } : date;
  }
  return { ok: true, patch: buildRowPatch(field, text) };
}

// ----------------------------------------------------------- customer action

/** `action: "link"` for a candidate the shopkeeper pressed (Requirement 10.22). */
export function buildLinkBody(customerId: string, saveAlias: boolean): CustomerActionBody {
  return { action: "link", customer_id: customerId, save_alias: saveAlias };
}

/** `action: "create_new"` with the trimmed name of 1 to 100 characters (Requirements 10.24, 12.6). */
export function buildCreateBody(name: string, saveAlias: boolean): CustomerActionBody | { error: "name" } {
  const checked = validateCustomerName(name);
  if (!checked.ok) return { error: "name" };
  return { action: "create_new", name: checked.value, save_alias: saveAlias };
}

// --------------------------------------------------------------- confirm-all

export function eligibleCount(rows: readonly { eligible_for_confirm_all: boolean }[]): number {
  let count = 0;
  for (const row of rows) if (row.eligible_for_confirm_all) count += 1;
  return count;
}

/** The confirm-all button is disabled when no line is eligible (Requirement 10.29). */
export function confirmAllDisabled(rows: readonly { eligible_for_confirm_all: boolean }[]): boolean {
  return eligibleCount(rows) === 0;
}

/** `{}`, or the acknowledgement only after the box was ticked (Requirements 3.25, 10.27). */
export function buildConfirmAllBody(
  acknowledged: boolean,
): Record<string, never> | { acknowledge_total_mismatch: true } {
  return acknowledged ? { acknowledge_total_mismatch: true } : {};
}

// --------------------------------------------------------------------- draft

export interface DraftOptions {
  customerId: string;
  language: ReminderLanguage;
  shopName?: string;
  includeProofNote: boolean;
}

/** `shop_name` only when typed (1 to 100 characters); `include_proof_note` always (Requirement 13.5). */
export function buildDraftBody(o: DraftOptions): DraftBody {
  const body: DraftBody = { customer_id: o.customerId, language: o.language, include_proof_note: o.includeProofNote };
  const shop = validateShopName(o.shopName ?? "");
  if (shop.ok && shop.value !== undefined) body.shop_name = shop.value;
  return body;
}

/** Characters as the Backend counts them: Unicode code points (F9, Requirement 13.9). */
export function countChars(text: string): number {
  return codePointLength(text);
}

export function isOverMessageLimit(text: string): boolean {
  return countChars(text) > MAX_MESSAGE_CHARS;
}

// ----------------------------------------------------------------- languages

/** `answer_language` for the active Language (Requirement 4.18). */
export function answerLanguageFor(lang: Language): AnswerLanguage {
  if (lang === "ur") return "urdu";
  if (lang === "roman") return "roman_urdu";
  return "english";
}

/** Preselected message language; English has no reminder, so nothing is preselected (Requirement 4.19). */
export function reminderLanguageFor(lang: Language): ReminderLanguage | undefined {
  if (lang === "ur") return "urdu";
  if (lang === "roman") return "roman_urdu";
  return undefined;
}

// ------------------------------------------------------------------ question

/** Trimmed text of 1 to 500 characters, else no request (Requirements 14.9, 14.11). */
export function buildQueryRequest(
  text: string,
  lang: Language,
  customerId?: string,
): QueryBody | { error: "QUERY_TEXT_INVALID" } {
  const trimmed = text.trim();
  const length = codePointLength(trimmed);
  if (length < 1 || length > MAX_QUERY_CHARS) return { error: "QUERY_TEXT_INVALID" };
  const body: QueryBody = { text: trimmed, answer_language: answerLanguageFor(lang) };
  if (customerId !== undefined) body.customer_id = customerId;
  return body;
}
