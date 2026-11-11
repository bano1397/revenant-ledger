import type { AuditReport, Gap, Occurrence, Totals } from "../api/schemas";
import type { Language } from "../i18n/language";
import { localiseDigits, type DigitOptions } from "./digits";
import { rupeeText } from "./money";

/**
 * The display text of a value that may be null (Requirement 15.16). Null and
 * undefined give `notAvailable` (the active Language's "not available" text),
 * never the formatted zero.
 */
export function fmtNullable<T>(
  value: T | null | undefined,
  fmt: (v: T) => string,
  notAvailable: string,
): string {
  return value === null || value === undefined ? notAvailable : fmt(value);
}

/** Every nullable value an audit report can carry, at report, totals, gap or occurrence level. */
export type AuditNullableField =
  | keyof Pick<Totals, "written_total_paisa" | "computed_total_paisa" | "difference_paisa" | "excluded_row_count">
  | keyof Pick<Gap, "last_jama_date">
  | keyof Pick<AuditReport, "model_used" | "page_number">
  | keyof Pick<Occurrence, "page_number">;

type AuditValue = number | string | null | undefined;

/**
 * The text for one audit-report value: paisa as Rupee_Display, counts and
 * page numbers as digits, dates and the model name exactly as returned.
 */
export function auditValueText(
  field: AuditNullableField,
  value: AuditValue,
  lang: Language,
  notAvailable: string,
  opts: DigitOptions = {},
): string {
  return fmtNullable<number | string>(
    value,
    (v) => {
      if (typeof v === "number" && field.endsWith("_paisa")) return rupeeText(v, lang, opts);
      if (field === "model_used") return String(v);
      return localiseDigits(String(v), lang, opts);
    },
    notAvailable,
  );
}
