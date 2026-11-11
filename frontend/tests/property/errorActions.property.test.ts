import fc from "fast-check";
import { describe, expect, it } from "vitest";
import { actionsFor, countdownStart, type ActionInput, type Screen } from "../../src/i18n/errorActions";
import { ERROR_CATALOG } from "../../src/i18n/errorCatalog";

const RUNS = { numRuns: 100 };

/** The seven reader codes other than READER_TOO_MANY_ROWS. */
const SEVEN_READER_CODES = new Set([
  "READER_BUSY", "READER_RATE_LIMITED", "READER_TIMEOUT", "READER_MODEL_UNAVAILABLE",
  "READER_UNREACHABLE", "READER_INVALID_RESPONSE", "READER_NOT_CONFIGURED",
]);

const SCREENS: Screen[] = ["capture", "review", "customers", "customer", "reminders", "reminder", "ask", "reports", "privacy", "notFound"];

const code = fc.oneof(
  { weight: 3, arbitrary: fc.constantFrom(...SEVEN_READER_CODES, "READER_TOO_MANY_ROWS", "DUPLICATE_ENTRY", "PAGE_ALREADY_UPLOADED") },
  { weight: 3, arbitrary: fc.constantFrom(...Object.keys(ERROR_CATALOG)) },
  { weight: 1, arbitrary: fc.stringMatching(/^[A-Z][A-Z_]{0,20}$/) },
);

const retryAfter = fc.oneof(
  fc.constant(undefined),
  fc.integer({ min: -10, max: 4000 }),
  fc.constantFrom(0, 1, 3600, 3601),
  fc.double({ min: -10, max: 4000, noNaN: false }),
);

const apiError: fc.Arbitrary<ActionInput> = fc.record(
  {
    error_code: code,
    http_status: fc.integer({ min: 400, max: 599 }),
    page_id: fc.string({ minLength: 1, maxLength: 12 }),
    reminder_id: fc.string({ minLength: 1, maxLength: 12 }),
    retry_after_seconds: retryAfter,
  },
  { requiredKeys: ["error_code"] },
);

describe("error actions", () => {
  // Feature: haunted-ui, Property 9: Error actions and countdown
  // For any Api_Error, `actionsFor` offers `read_again` if and only if the code is one of the seven reader codes
  // other than `READER_TOO_MANY_ROWS` and the error carries a `page_id`; never offers `read_again` for
  // `READER_TOO_MANY_ROWS`; offers `reject_row` and no other action for `DUPLICATE_ENTRY`; offers
  // `upload_duplicate` only for `PAGE_ALREADY_UPLOADED`; and `countdownStart` returns the value of
  // `retry_after_seconds` if it is an integer from 1 to 3600 and `undefined` otherwise.
  // **Validates: Requirements 3.9, 3.11, 3.12, 3.13, 3.18, 3.20, 3.22**
  it("Property 9: Error actions and countdown", () => {
    fc.assert(
      fc.property(apiError, fc.constantFrom(...SCREENS), (err, screen) => {
        const actions = actionsFor(err, { screen });
        const readAgain = actions.filter((a) => a.kind === "read_again");
        const carriesPageId = err.page_id !== undefined;

        expect(readAgain.length > 0).toBe(SEVEN_READER_CODES.has(err.error_code) && carriesPageId);
        for (const a of readAgain) expect(a).toEqual({ kind: "read_again", pageId: err.page_id });
        if (err.error_code === "READER_TOO_MANY_ROWS") expect(readAgain).toHaveLength(0);
        if (err.error_code === "DUPLICATE_ENTRY") expect(actions).toEqual([{ kind: "reject_row" }]);
        if (actions.some((a) => a.kind === "upload_duplicate")) expect(err.error_code).toBe("PAGE_ALREADY_UPLOADED");

        const v = err.retry_after_seconds;
        const expected = v !== undefined && Number.isInteger(v) && v >= 1 && v <= 3600 ? v : undefined;
        expect(countdownStart(err)).toBe(expected);
      }),
      RUNS,
    );
  });
});
