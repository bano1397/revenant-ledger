import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import fc from "fast-check";
import { describe, expect, it } from "vitest";
import { LANGUAGES } from "../../src/i18n";
import { catalogEntry } from "../../src/i18n/errorCatalog";

const RUNS = { numRuns: 100 };

const NOTICE_AND_SKIP = ["CORRECTION_LOG_FAILED", "CUSTOMER_UNRESOLVED", "UNCLEAR_FIELD", "LOW_CONFIDENCE", "READ_INTERRUPTED"];

/** The Backend `ErrorCode` values, read from messages.py as plain text, without the notice and skip codes. */
function backendErrorCodes(): string[] {
  const source = readFileSync(resolve(__dirname, "../../../backend/app/services/messages.py"), "utf8");
  const body = source.slice(source.indexOf("class ErrorCode("));
  const codes: string[] = [];
  for (const line of body.split("\n").slice(1)) {
    if (/^\S/.test(line)) break;
    const m = /^\s+[A-Z][A-Z0-9_]*\s*=\s*"([A-Z0-9_]+)"/.exec(line);
    if (m?.[1] !== undefined && !NOTICE_AND_SKIP.includes(m[1])) codes.push(m[1]);
  }
  return codes;
}

/** Requirement 3.2 codes, and the HTTP-status names of design.md (both Python spellings of 413 and 422). */
const LEDGER_CORE_AND_HTTP = [
  "ENTRY_NOT_FOUND", "ALREADY_CONFIRMED", "ALREADY_PROPOSED", "MANUAL_UNCONFIRM", "NON_ZERO_BALANCE",
  "MERGE_SOURCE_MISMATCH", "SELF_MERGE", "INVALID_MONTH_FORMAT",
  "BAD_REQUEST", "NOT_FOUND", "METHOD_NOT_ALLOWED", "CONFLICT", "UNPROCESSABLE_ENTITY", "UNPROCESSABLE_CONTENT",
  "REQUEST_ENTITY_TOO_LARGE", "CONTENT_TOO_LARGE", "UNSUPPORTED_MEDIA_TYPE", "INTERNAL_SERVER_ERROR",
  "TOO_MANY_REQUESTS", "SERVICE_UNAVAILABLE", "BAD_GATEWAY", "GATEWAY_TIMEOUT",
  "NETWORK_ERROR", "HTTP_ERROR",
];

const REQUIRED = [...new Set([...backendErrorCodes(), ...LEDGER_CORE_AND_HTTP])];

const textLength = (code: string, lang: (typeof LANGUAGES)[number]): number => {
  const text = catalogEntry(code)?.text[lang];
  return text === undefined || text.trim() === "" ? 0 : text.length;
};

describe("Error_Catalog", () => {
  it("reads at least the 56 codes of Requirement 3.1 from messages.py", () => {
    expect(backendErrorCodes().length).toBeGreaterThanOrEqual(56);
  });

  // Feature: haunted-ui, Property 7: Error_Catalog coverage
  // For any error code in the required set (the Backend `ErrorCode` values, the ledger-core and HTTP-status codes,
  // `NETWORK_ERROR`, `HTTP_ERROR`) and for any of the three Languages, the Error_Catalog has a text of 1 to 200
  // characters; and for any notice or skip code (`CORRECTION_LOG_FAILED`, `CUSTOMER_UNRESOLVED`, `UNCLEAR_FIELD`,
  // `LOW_CONFIDENCE`, `READ_INTERRUPTED`) and Language the text is 1 to 120 characters.
  // **Validates: Requirements 3.1, 3.2, 3.3, 3.4**
  it("Property 7: Error_Catalog coverage", () => {
    fc.assert(
      fc.property(fc.constantFrom(...REQUIRED), fc.constantFrom(...LANGUAGES), (code, lang) => {
        const n = textLength(code, lang);
        expect(n, `${code}:${lang}`).toBeGreaterThanOrEqual(1);
        expect(n, `${code}:${lang}`).toBeLessThanOrEqual(200);
      }),
      RUNS,
    );
    fc.assert(
      fc.property(fc.constantFrom(...NOTICE_AND_SKIP), fc.constantFrom(...LANGUAGES), (code, lang) => {
        const n = textLength(code, lang);
        expect(n, `${code}:${lang}`).toBeGreaterThanOrEqual(1);
        expect(n, `${code}:${lang}`).toBeLessThanOrEqual(120);
      }),
      RUNS,
    );
  });
});
