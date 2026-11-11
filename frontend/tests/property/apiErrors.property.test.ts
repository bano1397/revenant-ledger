import fc from "fast-check";
import { describe, expect, it } from "vitest";
import { normaliseError } from "../../src/api/errors";

const RUNS = { numRuns: 100 };

const isRecord = (v: unknown): v is Record<string, unknown> =>
  typeof v === "object" && v !== null && !Array.isArray(v);
const isWhole = (v: unknown): v is number => typeof v === "number" && Number.isSafeInteger(v) && v >= 0;

/** Oracle for Requirement 2.6, written from the requirement text. */
function expectedRetry(body: unknown, header: string | null): number | undefined {
  if (isRecord(body) && isWhole(body.retry_after_seconds)) return body.retry_after_seconds;
  if (header !== null && /^\s*[0-9]+\s*$/.test(header)) {
    const value = Number(header.trim());
    if (Number.isSafeInteger(value)) return value;
  }
  return undefined;
}

// Pass-through fields: each either well typed (must be copied) or ill typed (must be dropped).
const rejectedFile = fc.record(
  {
    position: fc.integer(),
    error_code: fc.string(),
    page_id: fc.option(fc.string(), { nil: null }),
  },
  { requiredKeys: ["position", "error_code"] },
);
const anyJson = fc.oneof(fc.string(), fc.integer(), fc.double({ noNaN: true, noDefaultInfinity: true }), fc.boolean(), fc.constant(null));
const passThrough = fc.record(
  {
    message_ur: fc.oneof(fc.string(), anyJson),
    page_id: fc.oneof(fc.string(), anyJson),
    missing_fields: fc.oneof(fc.array(fc.string()), fc.array(anyJson, { minLength: 1 }), anyJson),
    rejected_files: fc.oneof(fc.array(rejectedFile), fc.array(anyJson, { minLength: 1 }), anyJson),
    reminder_id: fc.oneof(fc.string(), anyJson),
    balance_paisa: fc.oneof(fc.maxSafeInteger(), anyJson),
    retry_after_seconds: fc.oneof(fc.nat(), fc.integer({ max: -1 }), anyJson),
  },
  { requiredKeys: [] },
);

const errorShape = fc
  .tuple(fc.string(), fc.string(), passThrough)
  .map(([error_code, message, extra]) => ({ error_code, message, ...extra }));
// JSON that is not the Backend error shape.
const notErrorShape = fc.oneof(
  passThrough.map((extra) => ({ message: "m", ...extra })),
  passThrough.map((extra) => ({ error_code: "E", ...extra })),
  fc.tuple(anyJson, anyJson, passThrough).map(([error_code, message, extra]) => ({ error_code, message, ...extra })),
  fc.array(anyJson),
  anyJson,
);
const bodyText = fc.oneof(
  errorShape.map((b) => JSON.stringify(b)),
  notErrorShape.map((b) => JSON.stringify(b)),
  fc.string(), // usually not JSON at all
  fc.constant(""),
);
const header = fc.oneof(
  fc.constant(null),
  fc.nat().map(String),
  fc.nat().map((n) => ` ${n} `),
  fc.integer({ max: -1 }).map(String),
  fc.double({ noNaN: true }).map(String),
  fc.constantFrom("", "abc", "Wed, 21 Oct 2015 07:28:00 GMT", "1e3", "99999999999999999999"),
  fc.string(),
);

describe("errors (property)", () => {
  // Feature: haunted-ui, Property 4: Error normalisation
  // **Validates: Requirements 2.2, 2.3, 2.6**
  it("Property 4: Error normalisation", () => {
    fc.assert(
      fc.property(fc.integer({ min: 100, max: 599 }), bodyText, header, (status, text, retryHeader) => {
        const err = normaliseError(status, text, retryHeader);
        let body: unknown;
        try {
          body = JSON.parse(text);
        } catch {
          body = undefined;
        }
        expect(err.http_status).toBe(status);
        expect(err.retry_after_seconds).toBe(expectedRetry(body, retryHeader));
        if (!("retry_after_seconds" in err)) expect(expectedRetry(body, retryHeader)).toBeUndefined();

        if (!isRecord(body) || typeof body.error_code !== "string" || typeof body.message !== "string") {
          expect(err.error_code).toBe("HTTP_ERROR");
          return;
        }
        expect(err.error_code).toBe(body.error_code);
        expect(err.message).toBe(body.message);
        const str = (v: unknown) => (typeof v === "string" ? v : undefined);
        expect(err.message_ur).toBe(str(body.message_ur));
        expect(err.page_id).toBe(str(body.page_id));
        expect(err.reminder_id).toBe(str(body.reminder_id));
        expect(err.balance_paisa).toBe(
          typeof body.balance_paisa === "number" && Number.isSafeInteger(body.balance_paisa) ? body.balance_paisa : undefined,
        );
        const mf = body.missing_fields;
        expect(err.missing_fields).toEqual(Array.isArray(mf) && mf.every((x) => typeof x === "string") ? mf : undefined);
        const rf = body.rejected_files;
        const rfOk =
          Array.isArray(rf) &&
          rf.every(
            (f) =>
              isRecord(f) &&
              Number.isSafeInteger(f.position) &&
              typeof f.error_code === "string" &&
              (f.page_id === undefined || f.page_id === null || typeof f.page_id === "string"),
          );
        expect(err.rejected_files).toEqual(rfOk ? rf : undefined);
      }),
      RUNS,
    );
  });
});
