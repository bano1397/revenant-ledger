import { describe, expect, it } from "vitest";
import { translate } from "../../src/i18n";
import { parseAmountInput } from "../../src/lib/amountInput";
import { describeBalance, rupeeText } from "../../src/lib/money";
import {
  validateCustomerName,
  validateDateInput,
  validatePageNumber,
  validatePhoto,
  validateShopName,
  validateYear,
} from "../../src/lib/validators";

describe("parseAmountInput", () => {
  it("builds integer paisa from Latin and Urdu digits", () => {
    expect(parseAmountInput("1500.50")).toEqual({ ok: true, paisa: 150050 });
    expect(parseAmountInput("12.5")).toEqual({ ok: true, paisa: 1250 });
    expect(parseAmountInput("0.01")).toEqual({ ok: true, paisa: 1 });
    expect(parseAmountInput("۱۵۰۰")).toEqual({ ok: true, paisa: 150000 });
    expect(parseAmountInput("9999999999.99")).toEqual({ ok: true, paisa: 999_999_999_999 });
  });

  it("rejects text that is not a plain amount as invalid", () => {
    for (const text of ["", " ", "abc", "1.2.3", "1.234", "-5", "1,5000", "15,00", ",500", "1,,500", "1,500,00", ".5", "12."]) {
      expect(parseAmountInput(text), text).toMatchObject({ ok: false, reason: "invalid" });
    }
  });

  it("rejects out-of-range amounts with the allowed range in the message", () => {
    const zero = parseAmountInput("0");
    expect(zero).toMatchObject({ ok: false, reason: "range" });
    expect(parseAmountInput("10000000000")).toMatchObject({ ok: false, reason: "range" });
    if (zero.ok) throw new Error("expected a range failure");
    expect(zero.message.params).toEqual({ min: "0.01", max: "9,999,999,999.99" });
    expect(translate("en", zero.message.key, zero.message.params)).toBe("Enter an amount from Rs. 0.01 to Rs. 9,999,999,999.99.");
  });
});

describe("balance wording", () => {
  it("shows an advance as the absolute amount with the advance label, no minus sign", () => {
    const { kind, absPaisa } = describeBalance(-25050);
    expect(kind).toBe("advance");
    expect(rupeeText(absPaisa, "en")).toBe("Rs. 250.50");
    expect(translate("en", "components.advance")).not.toContain("-");
  });
});

describe("validateDateInput", () => {
  it("sends the typed text unchanged and rejects empty or long text", () => {
    expect(validateDateInput("۵ نومبر")).toEqual({ ok: true, value: "۵ نومبر" });
    expect(validateDateInput("")).toMatchObject({ ok: false, reason: "empty" });
    const long = validateDateInput("x".repeat(51));
    expect(long).toMatchObject({ ok: false, reason: "too_long", message: { params: { max: 50 } } });
  });
});

describe("validateYear and validatePageNumber", () => {
  it("accepts blank or a whole number in range, with Urdu digits", () => {
    expect(validateYear("")).toEqual({ ok: true, value: undefined });
    expect(validateYear("۲۰۲۴")).toEqual({ ok: true, value: 2024 });
    expect(validatePageNumber("12")).toEqual({ ok: true, value: 12 });
    expect(validatePageNumber("  ")).toEqual({ ok: true, value: undefined });
  });

  it("rejects other values with the range in the message", () => {
    const year = validateYear("1899");
    expect(year).toMatchObject({ ok: false, message: { key: "validation.yearRange", params: { min: 1900, max: 2100 } } });
    expect(validateYear("2024.5").ok).toBe(false);
    const page = validatePageNumber("10000");
    expect(page).toMatchObject({ ok: false, message: { key: "validation.pageNumberRange", params: { min: 1, max: 9999 } } });
    expect(validatePageNumber("0").ok).toBe(false);
    if (page.ok) throw new Error("expected a failure");
    expect(translate("en", page.message.key, page.message.params)).toBe(
      "Enter a page number from 1 to 9999, or leave it blank.",
    );
  });
});

describe("validatePhoto", () => {
  it("returns the Error_Catalog code of the first failed check", () => {
    expect(validatePhoto({ size: 0, type: "image/png" })).toEqual({ ok: false, code: "IMAGE_EMPTY" });
    expect(validatePhoto({ size: 10_485_761, type: "image/png" })).toEqual({
      ok: false,
      code: "IMAGE_TOO_LARGE",
      params: { max_mb: 10 },
    });
    expect(validatePhoto({ size: 10, type: "image/gif" })).toEqual({ ok: false, code: "IMAGE_UNSUPPORTED_FORMAT" });
    expect(validatePhoto({ size: 10_485_760, type: "image/webp" })).toEqual({ ok: true });
  });
});

describe("name validators", () => {
  it("trims the customer name and applies the 1 to 100 rule", () => {
    expect(validateCustomerName("  علی  ")).toEqual({ ok: true, value: "علی" });
    expect(validateCustomerName("   ")).toMatchObject({ ok: false, reason: "empty", message: { params: { max: 100 } } });
    expect(validateCustomerName("a".repeat(101))).toMatchObject({ ok: false, reason: "too_long" });
  });

  it("omits a blank shop name and rejects more than 100 characters", () => {
    expect(validateShopName("")).toEqual({ ok: true, value: undefined });
    expect(validateShopName("Ali Store")).toEqual({ ok: true, value: "Ali Store" });
    expect(validateShopName("a".repeat(101))).toMatchObject({ ok: false, reason: "too_long", message: { params: { max: 100 } } });
  });
});
