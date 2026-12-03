import fc from "fast-check";
import { describe, expect, it } from "vitest";
import { parseAmountInput } from "../../src/lib/amountInput";
import { fromUrduDigits, toUrduDigits } from "../../src/lib/digits";
import { MAX_PAISA, MIN_PAISA, groupedAmount } from "../../src/lib/money";

const ARABIC_INDIC = "٠١٢٣٤٥٦٧٨٩";
const toArabicIndic = (s: string) => s.replace(/[0-9]/g, (d) => ARABIC_INDIC.charAt(Number(d)));

describe("fromUrduDigits", () => {
  it("maps Arabic-Indic ٠-٩ as well as Urdu ۰-۹", () => {
    expect(fromUrduDigits("٠١٢٣٤٥٦٧٨٩")).toBe("0123456789");
    expect(fromUrduDigits("۰۱۲۳۴۵۶۷۸۹")).toBe("0123456789");
    expect(fromUrduDigits("Rs. ١٥٠٠ / ۱۵۰۰")).toBe("Rs. 1500 / 1500");
  });
});

describe("parseAmountInput with grouping", () => {
  it("accepts correctly grouped amounts", () => {
    expect(parseAmountInput("1,500")).toEqual({ ok: true, paisa: 150000 });
    expect(parseAmountInput("1,500.50")).toEqual({ ok: true, paisa: 150050 });
    expect(parseAmountInput("1,500,000")).toEqual({ ok: true, paisa: 150_000_000 });
    expect(parseAmountInput("1,50,000")).toEqual({ ok: true, paisa: 15_000_000 });
    expect(parseAmountInput("۱٬۵۰۰")).toEqual({ ok: true, paisa: 150000 });
    expect(parseAmountInput("۱,۵۰۰")).toEqual({ ok: true, paisa: 150000 });
    expect(parseAmountInput("١٬٥٠٠")).toEqual({ ok: true, paisa: 150000 });
    expect(parseAmountInput(" ١٥٠٠ ")).toEqual({ ok: true, paisa: 150000 });
  });

  it("rejects misplaced separators", () => {
    for (const text of ["1,5000", "15,00", ",500", "1,500,", "1,,500", "1,50,00", "1٬5000", "1,500.505"]) {
      expect(parseAmountInput(text), text).toMatchObject({ ok: false, reason: "invalid" });
    }
  });

  it("still reports out-of-range grouped amounts as range", () => {
    expect(parseAmountInput("10,000,000,000")).toMatchObject({ ok: false, reason: "range" });
  });

  it("parses the app's own grouped display back to the same paisa, in every digit set", () => {
    fc.assert(
      fc.property(fc.integer({ min: MIN_PAISA, max: MAX_PAISA }), (paisa) => {
        const shown = groupedAmount(paisa);
        expect(parseAmountInput(shown)).toEqual({ ok: true, paisa });
        expect(parseAmountInput(toUrduDigits(shown))).toEqual({ ok: true, paisa });
        expect(parseAmountInput(toArabicIndic(shown).replace(/,/g, "٬"))).toEqual({ ok: true, paisa });
      }),
      { numRuns: 300 },
    );
  });
});
