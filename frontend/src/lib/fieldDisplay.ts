import type { RowFields } from "../api/schemas";
import { translate } from "../i18n";
import type { Language } from "../i18n/language";
import { formatDate } from "./dates";
import type { DigitOptions } from "./digits";
import type { FieldKey } from "./lantern";
import { rupeeText } from "./money";

/**
 * What a Page_Card shows for one field.
 * - `unclear`: the reader flagged the field; show the word "unclear", never a value.
 * - `empty`: no value and not flagged (for example an item that was not written);
 *   show "not available", never a default.
 * - `value`: the display text of the Backend's `current` value.
 */
export type FieldDisplay = { kind: "unclear" } | { kind: "empty" } | { kind: "value"; text: string };

/**
 * Display of one field (Requirements 6.4, 10.7, 10.32). An unclear field is
 * `unclear` even when `current` is not null. Customer and item text is
 * returned exactly as the Backend sent it (Requirement 4.13).
 */
export function fieldDisplay<K extends FieldKey>(
  field: RowFields[K],
  kind: K,
  lang: Language,
  opts: DigitOptions = {},
): FieldDisplay {
  if (field.unclear) return { kind: "unclear" };
  const value = field.current;
  if (value === null) return { kind: "empty" };
  return { kind: "value", text: valueText(kind, value, lang, opts) };
}

function valueText(kind: FieldKey, value: string | number, lang: Language, opts: DigitOptions): string {
  if (kind === "amount_paisa" && typeof value === "number") return rupeeText(value, lang, opts);
  if (kind === "date" && typeof value === "string") return formatDate(value, lang, opts);
  if (kind === "type" && value === "udhaar") return translate(lang, "entryType.udhaar");
  if (kind === "type" && value === "jama") return translate(lang, "entryType.jama");
  return String(value);
}

/** The visible text of a display: the value, or the translated "unclear" / "not available" word. */
export function fieldDisplayText(d: FieldDisplay, lang: Language): string {
  if (d.kind === "unclear") return translate(lang, "field.unclear");
  if (d.kind === "empty") return translate(lang, "common.notAvailable");
  return d.text;
}
