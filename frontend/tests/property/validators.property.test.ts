import fc from "fast-check";
import { describe, expect, it } from "vitest";
import { fromUrduDigits, toUrduDigits } from "../../src/lib/digits";
import { validateDateInput, validatePageNumber, validatePhoto, validateYear } from "../../src/lib/validators";

const RUNS = { numRuns: 200 };

describe("Feature: haunted-ui, Property 16: Date input validation", () => {
  /** **Validates: Requirements 7.9, 7.11** */
  it("accepts text of 1 to 50 characters and passes it on exactly as typed", () => {
    const text = fc.oneof(
      fc.string({ unit: "binary", maxLength: 70 }),
      fc.string({ unit: fc.constantFrom("۵", " ", "ن", "و", "م", "ب", "ر", "-", "2", "😀"), maxLength: 60 }),
    );
    fc.assert(
      fc.property(text, (s) => {
        const length = Array.from(s).length;
        const result = validateDateInput(s);
        expect(result.ok).toBe(length >= 1 && length <= 50);
        if (result.ok) expect(result.value).toBe(s);
      }),
      RUNS,
    );
  });
});

/** Oracle: blank is accepted as "not sent"; otherwise a whole number in range. */
function expectedWhole(text: string, min: number, max: number, digits?: number): { ok: boolean; value?: number } {
  const plain = fromUrduDigits(text).trim();
  if (plain === "") return { ok: true, value: undefined };
  if (!/^[0-9]+$/.test(plain) || (digits !== undefined && plain.length !== digits)) return { ok: false };
  const n = Number(BigInt(plain) > 100_000n ? 100_000n : BigInt(plain));
  return n >= min && n <= max ? { ok: true, value: n } : { ok: false };
}

function numberText(min: number, max: number): fc.Arbitrary<string> {
  return fc.oneof(
    fc.integer({ min, max }).map(String),
    fc.integer({ min, max }).map((n) => toUrduDigits(String(n))),
    fc.integer({ min: -20_000, max: 20_000 }).map(String),
    fc.integer({ min, max }).map((n) => `0${n}`),
    fc.integer({ min, max }).map((n) => ` ${n} `),
    fc.integer({ min, max }).map((n) => `${n}.5`),
    fc.constantFrom("", "  ", "abc", "1e3", "+5", "۲۰۲۴x"),
    fc.string({ maxLength: 8 }),
  );
}

describe("Feature: haunted-ui, Property 17: Upload input validators", () => {
  /** **Validates: Requirements 8.3, 8.6, 15.3** */
  it("validateYear accepts blank or a whole number from 1900 to 2100 only", () => {
    fc.assert(
      fc.property(numberText(1900, 2100), (text) => {
        const expected = expectedWhole(text, 1900, 2100, 4);
        const result = validateYear(text);
        expect(result.ok).toBe(expected.ok);
        if (result.ok) expect(result.value).toBe(expected.value);
      }),
      RUNS,
    );
  });

  it("validatePageNumber accepts blank or a whole number from 1 to 9999 only", () => {
    fc.assert(
      fc.property(numberText(1, 9999), (text) => {
        const expected = expectedWhole(text, 1, 9999);
        const result = validatePageNumber(text);
        expect(result.ok).toBe(expected.ok);
        if (result.ok) expect(result.value).toBe(expected.value);
      }),
      RUNS,
    );
  });

  it("validatePhoto returns the code for an empty, too large or unsupported file and no error otherwise", () => {
    const size = fc.oneof(
      fc.constantFrom(0, 1, 10_485_759, 10_485_760, 10_485_761),
      fc.integer({ min: 0, max: 30_000_000 }),
    );
    const type = fc.oneof(
      fc.constantFrom("image/jpeg", "image/png", "image/webp", "image/gif", "image/heic", "", "IMAGE/PNG", "application/pdf"),
      fc.string({ maxLength: 12 }),
    );
    fc.assert(
      fc.property(size, type, (bytes, mime) => {
        const result = validatePhoto({ size: bytes, type: mime });
        if (bytes === 0) expect(result).toMatchObject({ ok: false, code: "IMAGE_EMPTY" });
        else if (bytes > 10_485_760) expect(result).toMatchObject({ ok: false, code: "IMAGE_TOO_LARGE" });
        else if (!["image/jpeg", "image/png", "image/webp"].includes(mime)) {
          expect(result).toMatchObject({ ok: false, code: "IMAGE_UNSUPPORTED_FORMAT" });
        } else expect(result).toEqual({ ok: true });
      }),
      RUNS,
    );
  });
});
