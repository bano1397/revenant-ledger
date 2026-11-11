import fc from "fast-check";
import { describe, expect, it } from "vitest";
import { windowItems } from "../../src/api/paging";
import type { AuditReport, Balance, Share } from "../../src/api/schemas";
import { translate } from "../../src/i18n";
import { LANGUAGES } from "../../src/i18n/language";
import { filterByName } from "../../src/lib/filterWindow";
import { auditValueText, type AuditNullableField } from "../../src/lib/fmtNullable";
import { MAX_PAISA } from "../../src/lib/money";
import { classifyShareError, decideShare, type ShareEnv } from "../../src/lib/shareDecision";
import { singleFlight } from "../../src/lib/singleFlight";

const RUNS = { numRuns: 200 };

// Mixed case Latin, Urdu letters and spaces so substrings, case and trimming all matter.
const nameChar = fc.constantFrom(..."aAbBlLiI ی علکر".split(""));
const name = fc.string({ unit: nameChar, maxLength: 12 });

const card = fc.record<Balance>({
  customer_id: fc.uuid(),
  customer_name: name,
  balance_paisa: fc.integer({ min: -MAX_PAISA, max: MAX_PAISA }),
  is_advance: fc.boolean(),
  days_overdue: fc.nat(400),
  oldest_unpaid_date: fc.constant(null),
});

const query = fc.oneof(
  name,
  fc.tuple(fc.constantFrom("", " ", "  \t"), name, fc.constantFrom("", " ", "\n ")).map(([a, b, c]) => `${a}${b}${c}`),
);

describe("Feature: haunted-ui, Property 26: Customer search and show-more window", () => {
  // **Validates: Requirements 12.5, 12.14, 12.16**
  it("filterByName keeps exactly the case-insensitive substring matches, in order", () => {
    fc.assert(
      fc.property(fc.array(card, { maxLength: 30 }), query, (cards, q) => {
        const result = filterByName(cards, q);
        const needle = q.trim().toLowerCase();
        if (needle === "") {
          expect(result).toEqual(cards);
          return;
        }
        const expected = cards.filter((c) => c.customer_name.toLowerCase().includes(needle));
        expect(result).toHaveLength(expected.length);
        result.forEach((c, i) => expect(c).toBe(expected[i]));
      }),
      RUNS,
    );
  });

  it("windowItems returns a prefix of at most `shown` items and hasMore iff shown < length", () => {
    fc.assert(
      fc.property(fc.array(fc.nat(), { maxLength: 300 }), fc.nat(350), (items, shown) => {
        const { visible, hasMore } = windowItems(items, shown);
        expect(visible.length).toBeLessThanOrEqual(shown);
        expect(visible).toEqual(items.slice(0, visible.length));
        expect(visible.length).toBe(Math.min(items.length, shown));
        expect(hasMore).toBe(shown < items.length);
      }),
      RUNS,
    );
  });
});

const share = fc.record<Share>({
  share_link: fc.option(fc.constant("https://wa.me/920000000000?text=x"), { nil: null }),
  share_text: fc.option(fc.string(), { nil: null }),
  proof_url: fc.option(fc.constant("/reminders/r1/proof"), { nil: null }),
  proof_filename: fc.option(fc.constant("proof.png"), { nil: null }),
  proof_content_type: fc.option(fc.constant("image/png" as const), { nil: null }),
});

describe("Feature: haunted-ui, Property 28: Share decision", () => {
  // **Validates: Requirements 13.14, 13.15, 13.16, 13.17**
  it("decideShare is web_share iff proof_url, file, canShare(file) true and share all hold", () => {
    fc.assert(
      fc.property(
        share,
        fc.option(fc.boolean(), { nil: undefined }),
        fc.boolean(),
        fc.boolean(),
        (s, canShareResult, hasShare, hasFile) => {
          const file = hasFile ? new File(["x"], "proof.png", { type: "image/png" }) : null;
          const seen: File[][] = [];
          const env: ShareEnv = {};
          if (canShareResult !== undefined) {
            env.canShare = (d) => {
              seen.push(d.files);
              return canShareResult;
            };
          }
          if (hasShare) env.share = () => Promise.resolve();
          const expected =
            s.proof_url !== null && file !== null && canShareResult === true && hasShare ? "web_share" : "wa_link";
          expect(decideShare(s, env, file)).toBe(expected);
          for (const files of seen) expect(files).toEqual([file]);
        },
      ),
      RUNS,
    );
  });

  it("classifyShareError is cancelled only for an error named AbortError", () => {
    const errorName = fc.oneof(
      fc.constantFrom("AbortError", "NotAllowedError", "TypeError", "DataError", "abortError"),
      fc.string(),
    );
    const error = fc.oneof(
      errorName.map((n) => ({ value: new DOMException("x", n) as unknown, name: n as string | null })),
      errorName.map((n) => {
        const e = new Error("x");
        e.name = n;
        return { value: e as unknown, name: n as string | null };
      }),
      fc.oneof(fc.string(), fc.integer(), fc.constant(null), fc.constant(undefined)).map((v) => ({
        value: v as unknown,
        name: null,
      })),
    );
    fc.assert(
      fc.property(error, ({ value, name: n }) => {
        expect(classifyShareError(value)).toBe(n === "AbortError" ? "cancelled" : "failed");
      }),
      RUNS,
    );
  });
});

const paisa = fc.integer({ min: -MAX_PAISA, max: MAX_PAISA });
const iso = fc.constantFrom("2024-11-05", "2023-01-31");
const nullable = <T>(a: fc.Arbitrary<T>) => fc.option(a, { nil: null });

const report = fc.record<AuditReport>({
  page_id: fc.uuid(),
  page_number: nullable(fc.nat(500)),
  import_id: fc.uuid(),
  revision: fc.nat(10),
  generated_at: fc.constant("2024-11-05T10:00:00Z"),
  reference_date: nullable(iso),
  model_used: nullable(fc.constantFrom("gemini-2.5-flash", "0", "")),
  totals: fc.record({
    written_total_paisa: nullable(paisa),
    computed_total_paisa: nullable(paisa),
    difference_paisa: nullable(paisa),
    excluded_row_count: nullable(fc.nat(50)),
    status: fc.constantFrom("match", "mismatch", "no_written_total", "not_read"),
  }),
  suspicious_gaps: fc.array(
    fc.record({
      customer_key: fc.string(),
      display_name: fc.string(),
      customer_id: nullable(fc.uuid()),
      gap_days: fc.nat(400),
      last_jama_date: nullable(iso),
      outstanding_paisa: paisa,
    }),
    { maxLength: 3 },
  ),
  duplicate_lines: fc.array(
    fc.record({
      customer_key: fc.string(),
      amount_paisa: paisa,
      type: fc.constantFrom("udhaar", "jama"),
      date: iso,
      occurrences: fc.array(
        fc.record({ page_id: fc.uuid(), page_number: nullable(fc.nat(500)), line_number: fc.nat(40), row_id: fc.uuid() }),
        { maxLength: 3 },
      ),
    }),
    { maxLength: 2 },
  ),
});

function nullableValues(r: AuditReport): Array<[AuditNullableField, number | string | null]> {
  return [
    ["written_total_paisa", r.totals.written_total_paisa],
    ["computed_total_paisa", r.totals.computed_total_paisa],
    ["difference_paisa", r.totals.difference_paisa],
    ["excluded_row_count", r.totals.excluded_row_count],
    ["model_used", r.model_used],
    ["page_number", r.page_number],
    ...r.suspicious_gaps.map((g): [AuditNullableField, string | null] => ["last_jama_date", g.last_jama_date]),
    ...r.duplicate_lines.flatMap((d) =>
      d.occurrences.map((o): [AuditNullableField, number | null] => ["page_number", o.page_number]),
    ),
  ];
}

describe("Feature: haunted-ui, Property 30: Null report values are never shown as zero", () => {
  // **Validates: Requirements 15.16**
  it("every null field shows the active Language's 'not available' text, never the text of zero", () => {
    fc.assert(
      fc.property(report, fc.constantFrom(...LANGUAGES), fc.boolean(), (r, lang, urduDigits) => {
        const notAvailable = translate(lang, "common.notAvailable");
        for (const [field, value] of nullableValues(r)) {
          if (value !== null) continue;
          const text = auditValueText(field, value, lang, notAvailable, { urduDigits });
          expect(text).toBe(notAvailable);
          expect(text).not.toBe(auditValueText(field, 0, lang, notAvailable, { urduDigits }));
        }
      }),
      RUNS,
    );
  });
});

describe("Feature: haunted-ui, Property 31: Single flight", () => {
  // **Validates: Requirements 17.8**
  it("n calls while pending run the action once and share its result; a later call runs again", async () => {
    await fc.assert(
      fc.asyncProperty(fc.integer({ min: 1, max: 20 }), fc.boolean(), fc.integer(), async (n, fails, value) => {
        let runs = 0;
        let settle: (() => void) | null = null;
        const action = singleFlight(
          () =>
            new Promise<number>((resolve, reject) => {
              runs += 1;
              settle = () => (fails ? reject(new Error(String(value))) : resolve(value));
            }),
        );
        const calls = Array.from({ length: n }, () => action());
        expect(runs).toBe(1);
        expect(action.pending).toBe(true);
        calls.forEach((c) => expect(c).toBe(calls[0]));
        settle!();
        const outcomes = await Promise.allSettled(calls);
        for (const o of outcomes) {
          if (fails) expect(o).toEqual({ status: "rejected", reason: new Error(String(value)) });
          else expect(o).toEqual({ status: "fulfilled", value });
        }
        expect(action.pending).toBe(false);
        const again = action();
        expect(runs).toBe(2);
        settle!();
        await again.catch(() => undefined);
      }),
      RUNS,
    );
  });
});
