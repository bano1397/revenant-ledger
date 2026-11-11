import fc from "fast-check";
import { describe, expect, it } from "vitest";
import { DEFAULT_API_URL, isDemoBuild, normaliseBaseUrl } from "./env";

const RUNS = { numRuns: 200 };

const whitespace = fc
  .array(fc.constantFrom(" ", "\t", "\n", "\r", "\u00a0", "\u2003"), { maxLength: 6 })
  .map((chars) => chars.join(""));

describe("normaliseBaseUrl", () => {
  it("uses the default for unset, empty and whitespace values", () => {
    expect(normaliseBaseUrl(undefined)).toBe(DEFAULT_API_URL);
    expect(normaliseBaseUrl("")).toBe(DEFAULT_API_URL);
    expect(normaliseBaseUrl("   ")).toBe(DEFAULT_API_URL);
    expect(DEFAULT_API_URL).toBe("http://localhost:8000");
  });

  it("strips exactly one trailing slash", () => {
    expect(normaliseBaseUrl("http://x/")).toBe("http://x");
    expect(normaliseBaseUrl("http://x//")).toBe("http://x/");
    expect(normaliseBaseUrl("http://x")).toBe("http://x");
  });

  // Feature: haunted-ui, Property 1: Base URL normalisation
  // **Validates: Requirements 1.2, 1.3**
  it("property: blank gives default, otherwise one trailing slash is removed", () => {
    fc.assert(
      fc.property(
        fc.oneof(
          fc.constant(undefined),
          whitespace,
          fc.string(),
          fc.tuple(fc.webUrl(), fc.nat({ max: 3 })).map(([u, n]) => u + "/".repeat(n)),
        ),
        (raw) => {
          const out = normaliseBaseUrl(raw);
          if (raw === undefined || raw.trim() === "") {
            expect(out).toBe(DEFAULT_API_URL);
          } else if (raw.endsWith("/")) {
            expect(out + "/").toBe(raw);
          } else {
            expect(out).toBe(raw);
          }
        },
      ),
      RUNS,
    );
  });
});

describe("isDemoBuild", () => {
  it("accepts only the exact string true", () => {
    expect(isDemoBuild("true")).toBe(true);
    for (const v of [undefined, "", "True", "TRUE", "1", "true ", " true", "false"]) {
      expect(isDemoBuild(v)).toBe(false);
    }
  });

  // Feature: haunted-ui, Property 2: Demo build flag is strict
  // **Validates: Requirements 1.14, 20.3, 20.4**
  it("property: true if and only if the value is exactly 'true'", () => {
    const nearTrue = fc
      .tuple(whitespace, fc.constantFrom("true", "True", "TRUE", "tRue", "1", "yes"), whitespace)
      .map(([a, b, c]) => a + b + c);
    fc.assert(
      fc.property(fc.oneof(fc.constant(undefined), fc.string(), nearTrue), (raw) => {
        expect(isDemoBuild(raw)).toBe(raw === "true");
      }),
      RUNS,
    );
  });
});
