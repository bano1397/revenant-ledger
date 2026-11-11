import fc from "fast-check";
import { describe, expect, it } from "vitest";
import type { RowPatch } from "../../src/api/endpoints/rows";
import { LANGUAGES, type Language } from "../../src/i18n/language";
import {
  customerPanelReducer,
  initialCustomerPanelState,
  type CustomerPanelAction,
} from "../../src/lib/customerPanelState";
import { MAX_PAISA, MIN_PAISA } from "../../src/lib/money";
import {
  answerLanguageFor,
  buildConfirmAllBody,
  buildCreateBody,
  buildDraftBody,
  buildLinkBody,
  buildQueryRequest,
  buildRowPatch,
  confirmAllDisabled,
  countChars,
  eligibleCount,
  isOverMessageLimit,
  reminderLanguageFor,
} from "../../src/lib/requestBuilders";
import { validateCustomerName } from "../../src/lib/validators";

const RUNS = { numRuns: 200 };

/** Independent oracle: UTF-16 units minus the low half of each surrogate pair. */
function codePoints(s: string): number {
  let n = 0;
  for (let i = 0; i < s.length; i += 1) {
    const c = s.charCodeAt(i);
    const prev = i > 0 ? s.charCodeAt(i - 1) : 0;
    const pairedLow = c >= 0xdc00 && c <= 0xdfff && prev >= 0xd800 && prev <= 0xdbff;
    if (!pairedLow) n += 1;
  }
  return n;
}

/** Text mixing Urdu, emoji (surrogate pairs), Latin and whitespace. */
const unitChars = fc.constantFrom("ع", "ل", "ی", "۵", "😀", "a", "Z", " ", "\t", "\n", "\u00a0");
const mixedText = (maxLength: number) =>
  fc.oneof(fc.string({ unit: "binary", maxLength }), fc.string({ unit: unitChars, maxLength }));

describe("Feature: haunted-ui, Property 23: Row patch carries one field", () => {
  /** **Validates: Requirements 10.11** */
  it("returns exactly one key, that field, holding the value unchanged", () => {
    const patchInput = fc.oneof(
      fc.record({ field: fc.constant("date" as const), value: mixedText(50).filter((s) => codePoints(s) >= 1) }),
      fc.record({ field: fc.constant("customer" as const), value: mixedText(120) }),
      fc.record({ field: fc.constant("item" as const), value: mixedText(120) }),
      fc.record({ field: fc.constant("amount_paisa" as const), value: fc.integer({ min: MIN_PAISA, max: MAX_PAISA }) }),
      fc.record({ field: fc.constant("type" as const), value: fc.constantFrom("udhaar" as const, "jama" as const) }),
    );
    fc.assert(
      fc.property(patchInput, ({ field, value }) => {
        const patch: RowPatch = buildRowPatch(field, value as never);
        expect(Object.keys(patch)).toEqual([field]);
        expect(patch[field]).toBe(value);
        if (field === "amount_paisa") expect(Number.isInteger(patch.amount_paisa)).toBe(true);
      }),
      RUNS,
    );
  });
});

describe("Feature: haunted-ui, Property 24: Customer action bodies and name rule", () => {
  /** **Validates: Requirements 10.22, 10.23, 10.24, 12.6, 12.15** */
  it("link body carries the id and the flag", () => {
    fc.assert(
      fc.property(fc.string({ minLength: 1, maxLength: 40 }), fc.boolean(), (id, flag) => {
        expect(buildLinkBody(id, flag)).toEqual({ action: "link", customer_id: id, save_alias: flag });
      }),
      RUNS,
    );
  });

  it("create body and validateCustomerName accept iff the trimmed name has 1 to 100 characters", () => {
    const name = fc.oneof(
      mixedText(30),
      fc.tuple(fc.string({ unit: unitChars, maxLength: 4 }), fc.string({ unit: "binary", minLength: 95, maxLength: 105 }))
        .map(([pad, core]) => pad + core + pad),
    );
    fc.assert(
      fc.property(name, fc.boolean(), (text, flag) => {
        const trimmed = text.trim();
        const accept = codePoints(trimmed) >= 1 && codePoints(trimmed) <= 100;
        const body = buildCreateBody(text, flag);
        const checked = validateCustomerName(text);
        expect(checked.ok).toBe(accept);
        if (accept) {
          expect(body).toEqual({ action: "create_new", name: trimmed, save_alias: flag });
        } else {
          expect(body).toEqual({ error: "name" });
        }
      }),
      RUNS,
    );
  });

  it("save_alias starts false and returns to false after every request", () => {
    const action: fc.Arbitrary<CustomerPanelAction> = fc.oneof(
      fc.boolean().map((value) => ({ type: "set_save_alias" as const, value })),
      fc.constant({ type: "request_started" as const }),
      fc.constant({ type: "request_finished" as const }),
    );
    fc.assert(
      fc.property(fc.array(action, { maxLength: 30 }), (actions) => {
        let state = initialCustomerPanelState;
        expect(state.saveAlias).toBe(false);
        for (const a of actions) {
          state = customerPanelReducer(state, a);
          if (a.type === "request_finished") expect(state.saveAlias).toBe(false);
        }
      }),
      RUNS,
    );
  });
});

describe("Feature: haunted-ui, Property 25: Confirm-all eligibility and body", () => {
  /** **Validates: Requirements 3.25, 10.27, 10.28, 10.29** */
  it("counts eligible rows, disables at zero and adds the acknowledgement only when true", () => {
    const rows = fc.array(fc.record({ eligible_for_confirm_all: fc.boolean(), line_number: fc.nat(60) }), {
      maxLength: 60,
    });
    fc.assert(
      fc.property(rows, (list) => {
        const expected = list.filter((r) => r.eligible_for_confirm_all).length;
        expect(eligibleCount(list)).toBe(expected);
        expect(confirmAllDisabled(list)).toBe(expected === 0);
        expect("acknowledge_total_mismatch" in buildConfirmAllBody(false)).toBe(false);
        expect(buildConfirmAllBody(true)).toEqual({ acknowledge_total_mismatch: true });
      }),
      RUNS,
    );
  });
});

describe("Feature: haunted-ui, Property 27: Draft body and character counter", () => {
  /** **Validates: Requirements 13.5, 13.9** */
  it("includes shop_name only when non-empty and at most 100 characters, and always include_proof_note", () => {
    const shopName = fc.option(
      fc.oneof(mixedText(20), fc.string({ unit: "binary", minLength: 95, maxLength: 110 })),
      { nil: undefined },
    );
    const opts = fc.record({
      customerId: fc.uuid(),
      language: fc.constantFrom("urdu" as const, "roman_urdu" as const),
      shopName,
      includeProofNote: fc.boolean(),
    });
    fc.assert(
      fc.property(opts, (o) => {
        const body = buildDraftBody(o);
        const typed = o.shopName !== undefined && o.shopName.trim() !== "" && codePoints(o.shopName) <= 100;
        expect("shop_name" in body).toBe(typed);
        if (typed) expect(body.shop_name).toBe(o.shopName);
        expect(typeof body.include_proof_note).toBe("boolean");
        expect(body.include_proof_note).toBe(o.includeProofNote);
        expect(body.customer_id).toBe(o.customerId);
        expect(body.language).toBe(o.language);
      }),
      RUNS,
    );
  });

  it("countChars equals the code points and over-limit is count > 1000", () => {
    const text = fc.oneof(
      mixedText(40),
      fc.string({ unit: "binary", minLength: 990, maxLength: 1010 }),
      fc.string({ unit: fc.constantFrom("😀", "ع"), minLength: 995, maxLength: 1005 }),
    );
    fc.assert(
      fc.property(text, (s) => {
        const n = codePoints(s);
        expect(countChars(s)).toBe(n);
        expect(isOverMessageLimit(s)).toBe(n > 1000);
      }),
      RUNS,
    );
  });
});

describe("Feature: haunted-ui, Property 29: Question request builder and language mappings", () => {
  /** **Validates: Requirements 4.18, 4.19, 14.9, 14.11** */
  const expectedAnswer: Record<Language, string> = { ur: "urdu", roman: "roman_urdu", en: "english" };

  it("returns a body iff the trimmed text has 1 to 500 characters, with mapped language and optional customer_id", () => {
    const text = fc.oneof(
      mixedText(40),
      fc.tuple(fc.string({ unit: unitChars, maxLength: 5 }), fc.string({ unit: "binary", minLength: 495, maxLength: 505 }))
        .map(([pad, core]) => pad + core + pad),
    );
    fc.assert(
      fc.property(text, fc.constantFrom(...LANGUAGES), fc.option(fc.uuid(), { nil: undefined }), (s, lang, id) => {
        const trimmed = s.trim();
        const valid = codePoints(trimmed) >= 1 && codePoints(trimmed) <= 500;
        const result = buildQueryRequest(s, lang, id);
        if (!valid) {
          expect(result).toEqual({ error: "QUERY_TEXT_INVALID" });
          return;
        }
        expect(result).toMatchObject({ text: trimmed, answer_language: expectedAnswer[lang] });
        expect("error" in result).toBe(false);
        expect("customer_id" in result).toBe(id !== undefined);
        if (id !== undefined) expect(result).toMatchObject({ customer_id: id });
      }),
      RUNS,
    );
  });

  it("maps every Language to its answer and reminder language", () => {
    fc.assert(
      fc.property(fc.constantFrom(...LANGUAGES), (lang) => {
        expect(answerLanguageFor(lang)).toBe(expectedAnswer[lang]);
        const reminder = { ur: "urdu", roman: "roman_urdu", en: undefined }[lang];
        expect(reminderLanguageFor(lang)).toBe(reminder);
      }),
      RUNS,
    );
  });
});
