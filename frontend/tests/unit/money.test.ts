import { describe, expect, it } from "vitest";
import { formatDate } from "../../src/lib/dates";
import { describeBalance, rupeeDigits, rupeeText, splitPaisa } from "../../src/lib/money";

describe("money", () => {
  it("shows 150050 paisa as 1,500.50 and 150000 paisa as 1,500", () => {
    expect(rupeeText(150050, "en")).toBe("Rs. 1,500.50");
    expect(rupeeText(150000, "en")).toBe("Rs. 1,500");
    expect(rupeeText(150050, "roman")).toBe("Rs. 1,500.50");
  });

  it("puts the روپے suffix after the amount in Urdu, with optional Urdu digits", () => {
    expect(rupeeText(150050, "ur")).toBe("1,500.50 روپے");
    expect(rupeeText(150000, "ur", { urduDigits: true })).toBe("۱,۵۰۰ روپے");
    expect(rupeeText(150000, "en", { urduDigits: true })).toBe("Rs. 1,500");
  });

  it("pads a single-digit paisa remainder and groups large amounts", () => {
    expect(rupeeText(105, "en")).toBe("Rs. 1.05");
    expect(rupeeText(99_999_999_999_900, "en")).toBe("Rs. 999,999,999,999");
    expect(rupeeText(0, "en")).toBe("Rs. 0");
  });

  it("splits paisa with integer operations and builds digit strings", () => {
    expect(splitPaisa(150050)).toEqual({ rupees: 1500, paisa: 50 });
    expect(rupeeDigits(150050)).toBe("1500.50");
    expect(rupeeDigits(150000)).toBe("1500");
    expect(() => splitPaisa(1.5)).toThrow(RangeError);
  });

  it("describes a negative balance as an advance with its absolute value", () => {
    expect(describeBalance(-25000)).toEqual({ kind: "advance", absPaisa: 25000 });
    expect(describeBalance(25000)).toEqual({ kind: "due", absPaisa: 25000 });
    expect(describeBalance(0)).toEqual({ kind: "clear", absPaisa: 0 });
  });
});

describe("formatDate", () => {
  it("formats by string position with the month name of each Language", () => {
    expect(formatDate("2024-11-05", "ur")).toBe("5 نومبر 2024");
    expect(formatDate("2024-11-05", "en")).toBe("5 November 2024");
    expect(formatDate("2024-11-05", "roman")).toBe("5 Nov 2024");
    expect(formatDate("2024-11-05", "ur", { urduDigits: true })).toBe("۵ نومبر ۲۰۲۴");
  });

  it("returns text that is not a valid ISO date unchanged", () => {
    expect(formatDate("2023-02-29", "en")).toBe("2023-02-29");
    expect(formatDate("۵ نومبر", "ur")).toBe("۵ نومبر");
  });
});
