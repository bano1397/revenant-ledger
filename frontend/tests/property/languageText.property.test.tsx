import { render } from "@testing-library/react";
import fc from "fast-check";
import { describe, expect, it } from "vitest";
import { IsolatedText } from "../../src/components/IsolatedText";
import { LANGUAGES, type Language } from "../../src/i18n";
import { formatDate } from "../../src/lib/dates";
import { fromUrduDigits, toUrduDigits } from "../../src/lib/digits";
import { displayText } from "../../src/lib/text";
import { resolveInitialLanguage } from "../../src/state/LanguageProvider";

const RUNS = { numRuns: 100 };

// ---------------------------------------------------------------------------
// Property 10
// ---------------------------------------------------------------------------

/** Stored values: valid Languages, near misses, any string, null and undefined. */
const storedValue: fc.Arbitrary<string | null | undefined> = fc.oneof(
  fc.constantFrom(...LANGUAGES),
  fc.constantFrom("UR", "Ur", " ur", "en ", "urdu", "english", "Roman", "", "null", "undefined"),
  fc.string(),
  fc.constant(null),
  fc.constant(undefined),
);

/** Browser language tags: Urdu and non-Urdu tags, odd case, any string, undefined. */
const browserLang: fc.Arbitrary<string | undefined> = fc.oneof(
  fc.constantFrom("ur", "ur-PK", "ur-IN", "UR-pk", "Ur", "en-US", "en-GB", "pa-PK", "u", "", " ur", "hi"),
  fc.string().map((s) => `ur${s}`),
  fc.string(),
  fc.constant(undefined),
);

/** Oracle. Language tags are case-insensitive (BCP 47), so "UR-pk" counts as starting with `ur`. */
function expectedLanguage(stored: string | null | undefined, browser: string | undefined): Language {
  if (stored === "ur" || stored === "roman" || stored === "en") return stored;
  if (browser !== undefined && browser.toLowerCase().startsWith("ur")) return "ur";
  return "en";
}

describe("Feature: haunted-ui, Property 10: Initial Language resolution", () => {
  /** **Validates: Requirements 4.6, 4.7** */
  it("returns the valid stored value, else ur for an ur browser language, else en, and never throws", () => {
    fc.assert(
      fc.property(storedValue, browserLang, (stored, browser) => {
        let result: Language | undefined;
        expect(() => {
          result = resolveInitialLanguage(stored, browser);
        }).not.toThrow();
        expect(result).toBe(expectedLanguage(stored, browser));
      }),
      RUNS,
    );
  });
});

// ---------------------------------------------------------------------------
// Property 11
// ---------------------------------------------------------------------------

const URDU_CHARS = [..."اآبپتٹثجچحخدڈذرڑزژسشصضطظعغفقکگلمنںوہھءیےۓ۰۱۲۳۴۵۶۷۸۹،۔؟"];
const ROMAN_WORDS = ["Ali", "bhai", "ka", "kitna", "udhaar", "hai", "doodh", "2 kg", "chawal", "Rs. 500"];
const BIDI_CONTROLS = [
  "\u200E", // LRM
  "\u200F", // RLM
  "\u061C", // ALM
  "\u202A", // LRE
  "\u202B", // RLE
  "\u202C", // PDF
  "\u202D", // LRO
  "\u202E", // RLO
  "\u2066", // LRI
  "\u2067", // RLI
  "\u2068", // FSI
  "\u2069", // PDI
  "\u200C", // ZWNJ
  "\u200D", // ZWJ
];
const SPACING = [" ", "  ", "\t", "\n", "\u00A0"];

/** Backend-like text mixing Urdu, Roman Urdu, Latin digits, bidi controls and edge whitespace. */
const backendText: fc.Arbitrary<string> = fc.oneof(
  fc
    .array(
      fc.oneof(
        fc.constantFrom(...URDU_CHARS),
        fc.constantFrom(...ROMAN_WORDS),
        fc.constantFrom(...BIDI_CONTROLS),
        fc.constantFrom(...SPACING),
        fc.constantFrom("A", "z", "0", "9", "-", "/", "(", ")"),
      ),
      { maxLength: 20 },
    )
    .map((parts) => parts.join("")),
  fc.string({ unit: "grapheme", maxLength: 20 }),
  fc.string({ unit: "binary", maxLength: 20 }),
);

describe("Feature: haunted-ui, Property 11: Backend text is displayed unchanged", () => {
  /** **Validates: Requirements 4.13** */
  it("displayText returns its input unchanged", () => {
    fc.assert(
      fc.property(backendText, (s) => {
        expect(displayText(s)).toBe(s);
      }),
      RUNS,
    );
  });

  /** **Validates: Requirements 4.13** */
  it("IsolatedText renders text whose textContent equals the input", () => {
    fc.assert(
      fc.property(backendText, (s) => {
        const { container, unmount } = render(<IsolatedText text={s} />);
        try {
          expect(container.firstElementChild?.textContent).toBe(s);
        } finally {
          unmount();
        }
      }),
      RUNS,
    );
  });
});

// ---------------------------------------------------------------------------
// Property 12
// ---------------------------------------------------------------------------

const MONTH_NAMES: Record<Language, readonly string[]> = {
  ur: ["جنوری", "فروری", "مارچ", "اپریل", "مئی", "جون", "جولائی", "اگست", "ستمبر", "اکتوبر", "نومبر", "دسمبر"],
  roman: ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"],
  en: [
    "January",
    "February",
    "March",
    "April",
    "May",
    "June",
    "July",
    "August",
    "September",
    "October",
    "November",
    "December",
  ],
};

function monthLength(year: number, month: number): number {
  const leap = (year % 4 === 0 && year % 100 !== 0) || year % 400 === 0;
  return [31, leap ? 29 : 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31][month - 1] ?? 0;
}

function pad(n: number, width: number): string {
  return String(n).padStart(width, "0");
}

/** Independent validity oracle: ASCII `YYYY-MM-DD` naming a real calendar day. */
function isValidIso(s: string): boolean {
  const m = /^([0-9]{4})-([0-9]{2})-([0-9]{2})$/.exec(s);
  if (m === null) return false;
  const [y, mo, d] = [Number(m[1]), Number(m[2]), Number(m[3])];
  return mo >= 1 && mo <= 12 && d >= 1 && d <= monthLength(y, mo);
}

const validDate = fc
  .record({ year: fc.integer({ min: 0, max: 9999 }), month: fc.integer({ min: 1, max: 12 }) })
  .chain(({ year, month }) =>
    fc.integer({ min: 1, max: monthLength(year, month) }).map((day) => ({ year, month, day })),
  );

const notIsoDate: fc.Arbitrary<string> = fc
  .oneof(
    fc.constantFrom(
      "2024-02-30",
      "2023-02-29",
      "1900-02-29",
      "2024-13-01",
      "2024-00-10",
      "2024-11-00",
      "2024-04-31",
      "24-11-05",
      "2024-1-5",
      " 2024-11-05",
      "2024-11-05 ",
      "2024/11/05",
      "۲۰۲۴-۱۱-۰۵",
      "5 نومبر 2024",
      "unclear",
      "",
    ),
    fc.string(),
    fc
      .tuple(fc.integer({ min: 0, max: 9999 }), fc.integer({ min: 0, max: 99 }), fc.integer({ min: 0, max: 99 }))
      .map(([y, m, d]) => `${pad(y, 4)}-${pad(m, 2)}-${pad(d, 2)}`),
  )
  .filter((s) => !isValidIso(s));

const LATIN_DIGIT = /[0-9]/;
const URDU_DIGIT = /[۰-۹]/;

describe("Feature: haunted-ui, Property 12: Digit localisation and date display", () => {
  /** **Validates: Requirements 4.14, 4.15** */
  it("fromUrduDigits(toUrduDigits(s)) equals s for any string without Urdu digits", () => {
    // A string that already holds ۰-۹ or ٠-٩ cannot round-trip: fromUrduDigits turns them into 0-9.
    const noUrduDigits = (s: string) => !/[۰-۹٠-٩]/.test(s);
    fc.assert(
      fc.property(
        fc
          .oneof(fc.string(), fc.string({ unit: "grapheme" }), fc.stringMatching(/^[0-9a-z ]*$/))
          .filter(noUrduDigits),
        (s) => {
          expect(fromUrduDigits(toUrduDigits(s))).toBe(s);
        },
      ),
      RUNS,
    );
  });

  /** **Validates: Requirements 4.14, 4.15, 4.16** */
  it("formatDate shows day, year and the Language month name with unmixed digits", () => {
    fc.assert(
      fc.property(validDate, fc.constantFrom(...LANGUAGES), fc.boolean(), ({ year, month, day }, lang, urduDigits) => {
        const iso = `${pad(year, 4)}-${pad(month, 2)}-${pad(day, 2)}`;
        const out = formatDate(iso, lang, { urduDigits });
        const urdu = lang === "ur" && urduDigits;
        const dayText = urdu ? toUrduDigits(String(day)) : String(day);
        const yearText = urdu ? toUrduDigits(pad(year, 4)) : pad(year, 4);

        expect(out).toContain(dayText);
        expect(out).toContain(yearText);
        expect(out).toContain(MONTH_NAMES[lang][month - 1]);
        // Never mixed: only one digit system appears.
        if (urdu) expect(out).not.toMatch(LATIN_DIGIT);
        else expect(out).not.toMatch(URDU_DIGIT);
        // The date is still read back exactly once converted to Latin digits.
        expect(fromUrduDigits(out)).toBe(`${day} ${MONTH_NAMES[lang][month - 1]} ${pad(year, 4)}`);
      }),
      RUNS,
    );
  });

  /** **Validates: Requirements 4.16** */
  it("formatDate returns any string that is not a valid ISO date unchanged", () => {
    fc.assert(
      fc.property(notIsoDate, fc.constantFrom(...LANGUAGES), fc.boolean(), (s, lang, urduDigits) => {
        expect(formatDate(s, lang, { urduDigits })).toBe(s);
      }),
      RUNS,
    );
  });
});
