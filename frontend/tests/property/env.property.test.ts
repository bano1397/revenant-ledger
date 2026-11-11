import fc from "fast-check";
import { describe, expect, it } from "vitest";
import { DEFAULT_API_URL, isDemoBuild, normaliseBaseUrl } from "../../src/config/env";

const RUNS = { numRuns: 200 };

/** Strings that are empty or whitespace only. */
const blank = fc
  .array(fc.constantFrom(" ", "\t", "\n", "\r", "\u00a0", "\u2003", "\ufeff"), { maxLength: 6 })
  .map((chars) => chars.join(""));

/** URL-like strings, optionally followed by one or more slashes. */
const urlish = fc
  .tuple(
    fc.constantFrom("http://", "https://", ""),
    fc.string({ minLength: 1, maxLength: 20 }),
    fc.integer({ min: 0, max: 3 }),
  )
  .map(([scheme, body, slashes]) => scheme + body + "/".repeat(slashes));

describe("env", () => {
  // Feature: haunted-ui, Property 1: Base URL normalisation
  // **Validates: Requirements 1.2, 1.3**
  it("Property 1: Base URL normalisation", () => {
    fc.assert(
      fc.property(fc.option(fc.oneof(blank, urlish, fc.string()), { nil: undefined }), (raw) => {
        const result = normaliseBaseUrl(raw);
        if (raw === undefined || raw.trim() === "") {
          expect(result).toBe(DEFAULT_API_URL);
        } else if (raw.endsWith("/")) {
          expect(result).toBe(raw.slice(0, raw.length - 1));
        } else {
          expect(result).toBe(raw);
        }
      }),
      RUNS,
    );
    expect(DEFAULT_API_URL).toBe("http://localhost:8000");
    expect(normaliseBaseUrl("http://x/")).toBe("http://x");
    expect(normaliseBaseUrl("http://x//")).toBe("http://x/");
  });

  // Feature: haunted-ui, Property 2: Demo build flag is strict
  // **Validates: Requirements 1.14, 20.3, 20.4**
  it("Property 2: Demo build flag is strict", () => {
    const nearTrue = fc.constantFrom("true", "True", "TRUE", " true", "true ", "true\n", "1", "yes", "false", "");
    fc.assert(
      fc.property(fc.option(fc.oneof(nearTrue, fc.string()), { nil: undefined }), (raw) => {
        expect(isDemoBuild(raw)).toBe(raw === "true");
      }),
      RUNS,
    );
  });
});
