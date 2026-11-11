import fc from "fast-check";
import { describe, expect, it } from "vitest";
import type { Confidence, PageRow } from "../../src/api/schemas";
import { translate } from "../../src/i18n";
import { LANGUAGES } from "../../src/i18n/language";
import { fieldDisplay } from "../../src/lib/fieldDisplay";
import { FIELD_KEYS, confirmGate, lanternState, type FieldKey } from "../../src/lib/lantern";
import { MAX_PAISA, MIN_PAISA, splitPaisa } from "../../src/lib/money";
import { cardSpeech, cardSpeechParts, spokenAmount } from "../../src/lib/speechText";
import { ackKey } from "../../src/state/useAckStore";
import { makeRow } from "../helpers/pageRow";

const RUNS = { numRuns: 200 };

const confidence = fc.constantFrom<Confidence>("high", "medium", "low");
const flags = fc.record({ confidence, unclear: fc.boolean() });
const fieldFlags = fc.record({
  date: flags,
  customer: flags,
  item: flags,
  amount_paisa: flags,
  type: flags,
});
const fieldKey = fc.constantFrom<FieldKey>(...FIELD_KEYS);
const lang = fc.constantFrom(...LANGUAGES);

const LABEL_KEY = {
  date: "readAloud.date",
  customer: "readAloud.customer",
  item: "readAloud.item",
  amount_paisa: "readAloud.amount",
  type: "readAloud.type",
} as const;

describe("Feature: haunted-ui, Property 20: Lantern state", () => {
  /** **Validates: Requirements 11.1, 11.2, 11.3, 11.4, 11.6, 11.10** */
  it("is glow/unclear for unclear fields, glow for low, check for medium, none for high or acknowledged, and never changes the confidence", () => {
    fc.assert(
      fc.property(confidence, fc.boolean(), fc.boolean(), (conf, unclear, acknowledged) => {
        const input = Object.freeze({ confidence: conf, unclear });
        const state = lanternState(input, acknowledged);
        if (unclear) {
          expect(state).toEqual({ level: "glow", reason: "unclear", canAcknowledge: false });
        } else if (acknowledged || conf === "high") {
          expect(state.level).toBe("none");
          expect(state.reason).toBeNull();
        } else if (conf === "low") {
          expect(state).toEqual({ level: "glow", reason: "low", canAcknowledge: true });
        } else {
          expect(state).toEqual({ level: "check", reason: "medium", canAcknowledge: true });
        }
        expect(input).toEqual({ confidence: conf, unclear });
      }),
      RUNS,
    );
  });
});

function rowWithFlags(f: Record<FieldKey, { confidence: Confidence; unclear: boolean }>, rowId: string): PageRow {
  return makeRow(f, { row_id: rowId });
}

describe("Feature: haunted-ui, Property 21: Confirm gate", () => {
  /** **Validates: Requirements 11.9** */
  it("blocks exactly the glowing fields, counts them, never blocks medium, and full low acknowledgement leaves only unclear fields", () => {
    const rowId = fc.constantFrom("r1", "r2");
    const ackedFields = fc.subarray([...FIELD_KEYS]);
    const otherRowKeys = fc.subarray(FIELD_KEYS.map((k) => ackKey("other", k)));
    fc.assert(
      fc.property(fieldFlags, rowId, ackedFields, otherRowKeys, (f, id, ackedList, noise) => {
        const row = rowWithFlags(f, id);
        const acked = new Set([...ackedList.map((k) => ackKey(id, k)), ...noise]);
        const gate = confirmGate(row, acked);

        const expected = FIELD_KEYS.filter((k) => lanternState(f[k], ackedList.includes(k)).level === "glow");
        expect(gate.blocking).toEqual(expected);
        expect(gate.badgeCount).toBe(gate.blocking.length);
        for (const k of gate.blocking) expect(f[k].confidence === "medium" && !f[k].unclear).toBe(false);

        const allLow = FIELD_KEYS.filter((k) => f[k].confidence === "low" && !f[k].unclear);
        const fullAck = new Set([...acked, ...allLow.map((k) => ackKey(id, k))]);
        const unclearCount = FIELD_KEYS.filter((k) => f[k].unclear).length;
        expect(confirmGate(row, fullAck).badgeCount).toBe(unclearCount);
      }),
      RUNS,
    );
  });
});

/** Values wrapped in markers that no translated text contains, so "not contained" checks are exact. */
const marked = fc.string({ maxLength: 20 }).map((s) => `⟪${s}⟫`);
const valueFor: Record<FieldKey, fc.Arbitrary<string | number>> = {
  date: marked,
  customer: marked,
  item: marked,
  amount_paisa: fc.integer({ min: MIN_PAISA, max: MAX_PAISA }),
  type: fc.constantFrom("udhaar" as const, "jama" as const),
};

function withField(row: PageRow, key: FieldKey, patch: Record<string, unknown>): PageRow {
  return { ...row, fields: { ...row.fields, [key]: { ...row.fields[key], ...patch } } };
}

describe("Feature: haunted-ui, Property 22: Unclear fields are never shown or spoken as a value", () => {
  /** **Validates: Requirements 6.4, 6.5, 10.7, 10.32** */
  it("shows the unclear marker and speaks the unclear word, never the current or ai value", () => {
    const scenario = fieldKey.chain((key) =>
      fc.record({
        key: fc.constant(key),
        current: fc.option(valueFor[key], { nil: null }),
        ai: fc.option(valueFor[key], { nil: null }),
        confidence,
        lang,
        others: fieldFlags,
      }),
    );
    fc.assert(
      fc.property(scenario, ({ key, current, ai, confidence: conf, lang: l, others }) => {
        const base = makeRow({ ...others, [key]: { confidence: conf, unclear: true, current, ai } });
        expect(fieldDisplay(base.fields[key], key, l)).toEqual({ kind: "unclear" });

        const parts = cardSpeechParts(base, l);
        const index = FIELD_KEYS.indexOf(key) + 1;
        expect(parts[index]).toBe(`${translate(l, LABEL_KEY[key])}: ${translate(l, "field.unclear")}`);

        // The spoken card does not depend on the hidden values at all.
        const blank = withField(base, key, { current: null, ai: null });
        expect(cardSpeech(base, l).text).toBe(cardSpeech(blank, l).text);
        if (typeof current === "string" && key !== "type") expect(cardSpeech(base, l).text).not.toContain(current);
        if (typeof ai === "string" && key !== "type") expect(cardSpeech(base, l).text).not.toContain(ai);
      }),
      RUNS,
    );
  });

  it("speaks a clear amount from splitPaisa, equal to the displayed rupees and paisa", () => {
    fc.assert(
      fc.property(fc.integer({ min: MIN_PAISA, max: MAX_PAISA }), lang, (p, l) => {
        const row = makeRow({ amount_paisa: { current: p, ai: p, confidence: "high", unclear: false } });
        const { rupees, paisa } = splitPaisa(p);

        const spoken = spokenAmount(p, l);
        expect(cardSpeechParts(row, l)[FIELD_KEYS.indexOf("amount_paisa") + 1]).toBe(
          `${translate(l, "readAloud.amount")}: ${spoken}`,
        );
        const spokenNumbers = (spoken.match(/\d+/g) ?? []).map(Number);
        expect(spokenNumbers).toEqual(paisa === 0 ? [rupees] : [rupees, paisa]);

        const shown = fieldDisplay(row.fields.amount_paisa, "amount_paisa", l);
        if (shown.kind !== "value") throw new Error("expected a value");
        const m = /([\d,]+)(?:\.(\d{2}))?/.exec(shown.text);
        expect(m).not.toBeNull();
        expect(Number((m?.[1] ?? "").replace(/,/g, ""))).toBe(rupees);
        expect(Number(m?.[2] ?? "0")).toBe(paisa);
      }),
      RUNS,
    );
  });
});
