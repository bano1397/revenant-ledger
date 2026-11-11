import type { Language } from "../i18n/language";
import { localiseDigits, type DigitOptions } from "./digits";

/**
 * Money display from integer paisa (Requirement 7). Integer arithmetic only:
 * no float division, no toFixed, no parseFloat.
 */
export const MIN_PAISA = 1;
export const MAX_PAISA = 999_999_999_999;

function assertSafeInteger(p: number): void {
  if (!Number.isSafeInteger(p)) {
    throw new RangeError(`Paisa value must be a safe integer, got ${String(p)}`);
  }
}

/** Splits paisa into whole rupees and the paisa remainder (both carry the sign of `p`). */
export function splitPaisa(p: number): { rupees: number; paisa: number } {
  assertSafeInteger(p);
  const paisa = p % 100;
  // (p - remainder) is an exact multiple of 100, so this division is exact.
  const rupees = (p - paisa) / 100;
  return { rupees, paisa };
}

function groupThousands(digits: string): string {
  let out = "";
  for (let i = 0; i < digits.length; i += 1) {
    const fromEnd = digits.length - i;
    out += digits.charAt(i);
    if (fromEnd > 1 && (fromEnd - 1) % 3 === 0) out += ",";
  }
  return out;
}

function parts(p: number): { sign: string; rupees: string; paisa: string } {
  const { rupees, paisa } = splitPaisa(p);
  const absRupees = rupees < 0 ? -rupees : rupees;
  const absPaisa = paisa < 0 ? -paisa : paisa;
  return {
    sign: p < 0 ? "-" : "",
    rupees: String(absRupees),
    paisa: absPaisa === 0 ? "" : String(absPaisa).padStart(2, "0"),
  };
}

/** Thousands-separated amount without prefix or suffix: "1,500.50" | "1,500". */
export function groupedAmount(p: number): string {
  const { sign, rupees, paisa } = parts(p);
  return `${sign}${groupThousands(rupees)}${paisa === "" ? "" : `.${paisa}`}`;
}
/**
 * Rupee_Display: "Rs. 1,500.50" / "Rs. 1,500" for Roman Urdu and English,
 * "1,500.50 روپے" for Urdu. Two decimals only when the remainder is not zero.
 */
export function rupeeText(p: number, lang: Language, opts: DigitOptions = {}): string {
  const amount = groupedAmount(p);
  const text = lang === "ur" ? `${amount} روپے` : `Rs. ${amount}`;
  return localiseDigits(text, lang, opts);
}

/** Digits only, no prefix and no separators: "1500.50" | "1500". */
export function rupeeDigits(p: number): string {
  const { sign, rupees, paisa } = parts(p);
  return `${sign}${rupees}${paisa === "" ? "" : `.${paisa}`}`;
}

export type BalanceKind = "due" | "advance" | "clear";

/** Negative balances are an advance paid by the customer (Requirement 7.7). */
export function describeBalance(p: number): { kind: BalanceKind; absPaisa: number } {
  assertSafeInteger(p);
  if (p > 0) return { kind: "due", absPaisa: p };
  if (p < 0) return { kind: "advance", absPaisa: -p };
  return { kind: "clear", absPaisa: 0 };
}
