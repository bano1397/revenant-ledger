import fc from "fast-check";
import { describe, expect, it } from "vitest";
import { LANGUAGES, translate } from "../../src/i18n";
import { parseAmountInput } from "../../src/lib/amountInput";
import { fromUrduDigits } from "../../src/lib/digits";
import { MAX_PAISA, describeBalance, rupeeDigits, rupeeText } from "../../src/lib/money";

const RUNS = { numRuns: 200 };
const language = fc.constantFrom(...LANGUAGES);

/** Independent oracle: thousands grouping on the BigInt string. */
function grouped(n: bigint): string {
  return n.toString().replace(/\B(?=(\d{3})+(?!\d))/g, ",");
}

/** Integer-only parse of a `rupeeDigits` string back to paisa. */
function digitsToPaisa(text: string): bigint {
  const [whole = "", fraction = ""] = text.split(".");
  return BigInt(whole) * 100n + BigInt(fraction.padEnd(2, "0"));
}

describe("Feature: haunted-ui, Property 13: Rupee_Display round trip", () => {
  /** **Validates: Requirements 7.1, 7.2, 7.3, 7.4** */
  it("shows grouped whole rupees, two decimals only for a remainder, the prefix or suffix, and round-trips", () => {
    fc.assert(
      fc.property(fc.integer({ min: 0, max: MAX_PAISA }), language, fc.boolean(), (p, lang, urduDigits) => {
        const text = fromUrduDigits(rupeeText(p, lang, { urduDigits }));
        const remainder = BigInt(p) % 100n;
        const whole = grouped(BigInt(p) / 100n);
        const amount = remainder === 0n ? whole : `${whole}.${remainder.toString().padStart(2, "0")}`;
        expect(text).toBe(lang === "ur" ? `${amount} روپے` : `Rs. ${amount}`);
        expect(/\.\d{2}/.test(text)).toBe(remainder !== 0n);
        expect(digitsToPaisa(rupeeDigits(p))).toBe(BigInt(p));
      }),
      RUNS,
    );
  });
});

const digitString = (min: number, max: number) =>
  fc.array(fc.constantFrom(..."0123456789"), { minLength: min, maxLength: max }).map((d) => d.join(""));
const decimals = fc.option(digitString(1, 2), { nil: undefined });
const withDecimals = (whole: string, fraction: string | undefined) => (fraction === undefined ? whole : `${whole}.${fraction}`);
const validAmount = fc.integer({ min: 1, max: MAX_PAISA }).map(rupeeDigits);

describe("Feature: haunted-ui, Property 14: Amount input parser", () => {
  /** **Validates: Requirements 7.5, 7.6** */
  it("parses rupeeDigits back to the same paisa", () => {
    fc.assert(
      fc.property(fc.integer({ min: 1, max: MAX_PAISA }), (p) => {
        expect(parseAmountInput(rupeeDigits(p))).toEqual({ ok: true, paisa: p });
      }),
      RUNS,
    );
  });

  it("rejects well-formed amounts outside 1 to 999,999,999,999 paisa as range", () => {
    const zero = fc.tuple(digitString(1, 4).map((d) => d.replace(/./g, "0")), fc.option(fc.constantFrom("0", "00"), { nil: undefined }));
    const tooLarge = fc.tuple(
      fc.tuple(fc.constantFrom(..."123456789"), digitString(10, 14)).map(([a, b]) => a + b),
      decimals,
    );
    fc.assert(
      fc.property(fc.oneof(zero, tooLarge), ([whole, fraction]) => {
        expect(parseAmountInput(withDecimals(whole, fraction))).toMatchObject({ ok: false, reason: "range" });
      }),
      RUNS,
    );
  });

  it("rejects empty text, letters, minus signs, extra dots and long decimals as invalid", () => {
    const insertAt = (base: string, extra: string) =>
      fc.nat({ max: base.length }).map((i) => base.slice(0, i) + extra + base.slice(i));
    const invalid = fc.oneof(
      fc.constant(""),
      fc.tuple(validAmount, fc.constantFrom("a", "Z", "x", "ک", "ب")).chain(([v, l]) => insertAt(v, l)),
      validAmount.map((v) => `-${v}`),
      fc.tuple(digitString(1, 6), digitString(0, 2), digitString(0, 2)).map(([a, b, c]) => `${a}.${b}.${c}`),
      fc.tuple(digitString(1, 6), digitString(3, 6)).map(([a, b]) => `${a}.${b}`),
    );
    fc.assert(
      fc.property(invalid, (text) => {
        expect(parseAmountInput(text)).toMatchObject({ ok: false, reason: "invalid" });
      }),
      RUNS,
    );
  });
});

describe("Feature: haunted-ui, Property 15: Balance classification", () => {
  /** **Validates: Requirements 7.7** */
  it("classifies by sign with the absolute value, and an advance never shows a minus sign", () => {
    const balance = fc.oneof(fc.integer({ min: -MAX_PAISA, max: MAX_PAISA }), fc.maxSafeInteger().map((n) => -n));
    fc.assert(
      fc.property(fc.oneof(balance, fc.integer()), language, fc.boolean(), (p, lang, urduDigits) => {
        const result = describeBalance(p);
        if (p < 0) {
          expect(result).toEqual({ kind: "advance", absPaisa: -p });
          const shown = `${rupeeText(result.absPaisa, lang, { urduDigits })} ${translate(lang, "components.advance")}`;
          expect(shown).not.toMatch(/[-\u2212]/);
        } else if (p === 0) {
          expect(result.kind).toBe("clear");
        } else {
          expect(result).toEqual({ kind: "due", absPaisa: p });
        }
      }),
      RUNS,
    );
  });
});
