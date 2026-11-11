import type { Language } from "../i18n/language";

/** Extended Arabic-Indic digits used for Urdu (Requirement 4.15). */
const URDU_DIGITS = "۰۱۲۳۴۵۶۷۸۹";

export interface DigitOptions {
  /** Show Extended Arabic-Indic digits; applies only when the Language is Urdu. */
  urduDigits?: boolean;
}

/** Maps Latin digits 0-9 to ۰-۹; every other character is unchanged. */
export function toUrduDigits(s: string): string {
  return s.replace(/[0-9]/g, (d) => URDU_DIGITS.charAt(d.charCodeAt(0) - 48));
}

/** Maps ۰-۹ to Latin digits 0-9; every other character is unchanged. */
export function fromUrduDigits(s: string): string {
  return s.replace(/[۰-۹]/g, (d) => String(URDU_DIGITS.indexOf(d)));
}

/** Applies Urdu digits only for Urdu with the option on (Requirements 4.14, 4.15). */
export function localiseDigits(s: string, lang: Language, opts: DigitOptions = {}): string {
  return lang === "ur" && opts.urduDigits === true ? toUrduDigits(s) : s;
}
