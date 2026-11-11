import fc from "fast-check";
import { describe, expect, it } from "vitest";
import { LANGUAGES, MESSAGE_KEYS, messages } from "../../src/i18n";
import { placeholdersOf } from "../../src/i18n/keys";
import { renderTemplate, type TemplateParams } from "../../src/i18n/template";

const RUNS = { numRuns: 100 };

const NAMES = ["page_id", "max_mb", "n", "name", "amount"] as const;

/** Parameter values: never contain a brace, since values are inserted unchanged. */
const value: fc.Arbitrary<string | number> = fc.oneof(
  fc.string({ maxLength: 10 }).filter((s) => !/[{}]/.test(s)),
  fc.constantFrom("علی", "Ali", " ", "۱۲۳"),
  fc.integer({ min: -1_000_000, max: 1_000_000 }),
);

/** Template text, including stray `{`, `}`, `[`, `]`, whitespace and Urdu letters. */
const text = fc
  .array(fc.constantFrom("a", "Z", " ", "\n", ".", "(", ")", "{", "}", "[", "]", "ک", "ھ", "۵", ":"), {
    maxLength: 8,
  })
  .map((cs) => cs.join(""));

const placeholder = fc.constantFrom(...NAMES).map((n) => `{${n}}`);

const clause = fc
  .array(fc.oneof(text, placeholder), { minLength: 1, maxLength: 4 })
  .map((parts) => `[[${parts.join("")}]]`);

const template = fc.array(fc.oneof(text, placeholder, clause), { maxLength: 8 }).map((p) => p.join(""));

/** Any subset of the given names, each with a value. */
function paramsFor(names: readonly string[]): fc.Arbitrary<Record<string, string | number>> {
  return fc
    .subarray([...names])
    .chain((chosen) => fc.tuple(...chosen.map(() => value)).map((vs) => Object.fromEntries(chosen.map((n, i) => [n, vs[i]]))));
}

function checkRendering(tpl: string, names: readonly string[], params: TemplateParams): void {
  const out = renderTemplate(tpl, params);
  expect(out).not.toMatch(/[{}]/);
  if (names.every((n) => params[n] !== undefined)) {
    for (const n of names) expect(out).toContain(String(params[n]));
  }
}

describe("Property 8: Rendered text never shows a placeholder", () => {
  // Feature: haunted-ui, Property 8: Rendered text never shows a placeholder
  // **Validates: Requirements 3.7**
  it("holds for arbitrary templates with {name} placeholders and [[ ... ]] clauses", () => {
    fc.assert(
      fc.property(template, paramsFor(NAMES), (tpl, params) => {
        checkRendering(tpl, placeholdersOf(tpl), params);
      }),
      RUNS,
    );
  });

  // Feature: haunted-ui, Property 8: Rendered text never shows a placeholder
  // **Validates: Requirements 3.7**
  it("holds when every parameter is supplied (output contains each value)", () => {
    fc.assert(
      fc.property(template, fc.tuple(...NAMES.map(() => value)), (tpl, vs) => {
        const params = Object.fromEntries(NAMES.map((n, i) => [n, vs[i]]));
        checkRendering(tpl, placeholdersOf(tpl), params);
      }),
      RUNS,
    );
  });

  // Feature: haunted-ui, Property 8: Rendered text never shows a placeholder
  // **Validates: Requirements 3.7**
  it("holds for every real message key in all three Languages with any subset of values", () => {
    for (const lang of LANGUAGES) {
      for (const key of MESSAGE_KEYS) {
        const tpl = messages[lang][key];
        const names = placeholdersOf(tpl);
        fc.assert(
          fc.property(paramsFor(names), (params) => checkRendering(tpl, names, params)),
          RUNS,
        );
      }
    }
  });
});
