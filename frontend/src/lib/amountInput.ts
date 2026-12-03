import { fromUrduDigits } from "./digits";
import { MAX_PAISA, MIN_PAISA, groupedAmount } from "./money";
import type { Invalid } from "./validationMessage";

/**
 * Typed amount -> integer paisa (Requirements 7.5, 7.6). String and integer
 * operations only: no parseFloat, no toFixed, no float math.
 */
export type AmountParse = { ok: true; paisa: number } | Invalid<"invalid" | "range">;

const AMOUNT = /^([0-9][0-9,]*)(?:\.([0-9]{1,2}))?$/;
const PLAIN_WHOLE = /^[0-9]+$/;
/** 1,500 and 1,500,000: groups of three. */
const GROUPED_THOUSANDS = /^[0-9]{1,3}(?:,[0-9]{3})+$/;
/** 1,50,000 (lakh grouping, common in Pakistan): last group of three, groups of two before it. */
const GROUPED_LAKHS = /^[0-9]{1,2}(?:,[0-9]{2})+,[0-9]{3}$/;
/** Arabic thousands separator (U+066C), as in ۱٬۵۰۰. */
const ARABIC_THOUSANDS = /\u066C/g;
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

/** The whole-rupee digits when `raw` is plain or correctly grouped, else null. */
function wholeDigits(raw: string): string | null {
  if (PLAIN_WHOLE.test(raw)) return raw;
  if (GROUPED_THOUSANDS.test(raw) || GROUPED_LAKHS.test(raw)) return raw.replace(/,/g, "");
  return null;
}

/**
 * Accepts Latin, Urdu or Arabic-Indic digits, optional comma grouping ("1,500",
 * "1,50,000", "۱٬۵۰۰"), and an optional dot with 1 or 2 decimals; surrounding
 * spaces are ignored. Misplaced commas ("1,5000", "15,00") are invalid.
 */
export function parseAmountInput(text: string): AmountParse {
  const match = AMOUNT.exec(fromUrduDigits(text).replace(ARABIC_THOUSANDS, ",").trim());
  if (match === null) return INVALID;
  const digits = wholeDigits(match[1] ?? "");
  if (digits === null) return INVALID;
  const whole = digits.replace(/^0+/, "");
  if (whole.length > MAX_RUPEE_DIGITS) return RANGE;
  const fraction = (match[2] ?? "").padEnd(2, "0");
  const paisa = digitsToInt(whole) * 100 + digitsToInt(fraction);
  if (paisa < MIN_PAISA || paisa > MAX_PAISA) return RANGE;
  return { ok: true, paisa };
}
