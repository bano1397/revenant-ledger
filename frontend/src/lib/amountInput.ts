import { fromUrduDigits } from "./digits";
import { MAX_PAISA, MIN_PAISA, groupedAmount } from "./money";
import type { Invalid } from "./validationMessage";

/**
 * Typed amount -> integer paisa (Requirements 7.5, 7.6). String and integer
 * operations only: no parseFloat, no toFixed, no float math.
 */
export type AmountParse = { ok: true; paisa: number } | Invalid<"invalid" | "range">;

const PLAIN_AMOUNT = /^([0-9]+)(?:\.([0-9]{1,2}))?$/;
/** MAX_PAISA has 10 whole-rupee digits (9,999,999,999.99). */
const MAX_RUPEE_DIGITS = 10;

function digitsToInt(digits: string): number {
  let n = 0;
  for (let i = 0; i < digits.length; i += 1) n = n * 10 + (digits.charCodeAt(i) - 48);
  return n;
}

const INVALID: AmountParse = { ok: false, reason: "invalid", message: { key: "validation.amountInvalid" } };
const RANGE: AmountParse = {
  ok: false,
  reason: "range",
  message: { key: "validation.amountRange", params: { min: groupedAmount(MIN_PAISA), max: groupedAmount(MAX_PAISA) } },
};

/** Accepts Latin or Urdu digits with an optional dot and 1 or 2 decimals; surrounding spaces are ignored. */
export function parseAmountInput(text: string): AmountParse {
  const match = PLAIN_AMOUNT.exec(fromUrduDigits(text).trim());
  if (match === null) return INVALID;
  const whole = (match[1] ?? "").replace(/^0+/, "");
  if (whole.length > MAX_RUPEE_DIGITS) return RANGE;
  const fraction = (match[2] ?? "").padEnd(2, "0");
  const paisa = digitsToInt(whole) * 100 + digitsToInt(fraction);
  if (paisa < MIN_PAISA || paisa > MAX_PAISA) return RANGE;
  return { ok: true, paisa };
}
