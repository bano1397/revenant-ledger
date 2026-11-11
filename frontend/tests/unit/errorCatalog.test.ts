import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { describe, expect, it } from "vitest";
import { normaliseError } from "../../src/api/errors";
import { LANGUAGES } from "../../src/i18n";
import { actionsFor, countdownStart } from "../../src/i18n/errorActions";
import {
  BACKEND_ERROR_CODES,
  ERROR_CATALOG,
  GENERIC_ENTRY,
  NOTICE_AND_SKIP_CODES,
  REQUIRED_ERROR_CODES,
  catalogEntry,
  errorDetailLine,
  renderErrorText,
} from "../../src/i18n/errorCatalog";
import { placeholdersOf } from "../../src/i18n/keys";

const repoRoot = resolve(__dirname, "../../..");
const messagesPy = readFileSync(resolve(repoRoot, "backend/app/services/messages.py"), "utf8");
const errorsJson = JSON.parse(
  readFileSync(resolve(__dirname, "../mock-backend/data/errors.json"), "utf8"),
) as Record<string, { status: number; body: Record<string, unknown> }>;

/** Members of `class ErrorCode(StrEnum)` read as plain text (no Python needed). */
function backendErrorCodeMembers(source: string): string[] {
  const start = source.indexOf("class ErrorCode(");
  expect(start).toBeGreaterThanOrEqual(0);
  const lines = source.slice(start).split("\n").slice(1);
  const members: string[] = [];
  for (const line of lines) {
    if (/^\S/.test(line)) break; // next top-level statement ends the class
    const m = /^\s+([A-Z][A-Z0-9_]*)\s*=\s*"([A-Z0-9_]+)"/.exec(line);
    if (m) members.push(m[2] ?? "");
  }
  return members;
}

const ARABIC_SCRIPT = /[\u0600-\u06FF]/;
const RAW_CODE = /\b[A-Z]{2,}(?:_[A-Z]+)+\b/;
const ALL_CODES = Object.keys(ERROR_CATALOG);

describe("Error_Catalog coverage of the Backend", () => {
  const members = backendErrorCodeMembers(messagesPy);

  it("has an entry for every ErrorCode member of messages.py", () => {
    expect(members.length).toBeGreaterThan(0);
    for (const code of members) expect(catalogEntry(code), code).toBeDefined();
  });

  it("lists exactly the ErrorCode error members (notice and skip codes apart)", () => {
    const skip = new Set<string>(NOTICE_AND_SKIP_CODES);
    const errorMembers = members.filter((c) => !skip.has(c)).sort();
    expect([...BACKEND_ERROR_CODES].sort()).toEqual(errorMembers);
    expect(members.filter((c) => skip.has(c)).sort()).toEqual([...NOTICE_AND_SKIP_CODES].sort());
  });

  it("knows the error_code of every recorded Backend error body", () => {
    for (const [name, fixture] of Object.entries(errorsJson)) {
      const err = normaliseError(fixture.status, JSON.stringify(fixture.body), null);
      expect(catalogEntry(err.error_code), name).toBeDefined();
      for (const lang of LANGUAGES) {
        const text = renderErrorText(err.error_code, lang, err);
        expect(text, `${name}:${lang}`).not.toMatch(/[{}]/);
      }
    }
  });
});

describe("Error_Catalog texts", () => {
  it("has 1 to 200 characters per Language for every required code (Req 3.4, 18.5)", () => {
    for (const code of REQUIRED_ERROR_CODES) {
      for (const lang of LANGUAGES) {
        const text = catalogEntry(code)?.text[lang] ?? "";
        expect(text.trim().length, `${code}:${lang}`).toBeGreaterThan(0);
        expect(text.length, `${code}:${lang}`).toBeLessThanOrEqual(200);
      }
    }
  });

  it("has 1 to 120 characters per Language for notice and skip codes (Req 3.3)", () => {
    for (const code of NOTICE_AND_SKIP_CODES) {
      for (const lang of LANGUAGES) {
        const text = catalogEntry(code)?.text[lang] ?? "";
        expect(text.trim().length, `${code}:${lang}`).toBeGreaterThan(0);
        expect(text.length, `${code}:${lang}`).toBeLessThanOrEqual(120);
      }
    }
  });

  it("leaves no unfilled placeholder, with or without data (Req 3.7, 18.5)", () => {
    const full = { max_mb: 10, max_pages: 50, balance_paisa: 150050 };
    for (const code of ALL_CODES) {
      for (const lang of LANGUAGES) {
        expect(renderErrorText(code, lang), `${code}:${lang}`).not.toMatch(/[{}]|\[\[|\]\]/);
        expect(renderErrorText(code, lang, full), `${code}:${lang}`).not.toMatch(/[{}]|\[\[|\]\]/);
      }
    }
  });

  it("uses the same placeholders in every Language of an entry", () => {
    for (const [code, entry] of Object.entries(ERROR_CATALOG)) {
      const expected = placeholdersOf(entry.text.en);
      expect(placeholdersOf(entry.text.ur), code).toEqual(expected);
      expect(placeholdersOf(entry.text.roman), code).toEqual(expected);
    }
  });

  it("writes Urdu in Arabic script, Roman Urdu and English in Latin, and never shows a raw code", () => {
    for (const [code, entry] of [...Object.entries(ERROR_CATALOG), ["generic", GENERIC_ENTRY] as const]) {
      expect(entry.text.ur, code).toMatch(ARABIC_SCRIPT);
      expect(entry.text.roman, code).not.toMatch(ARABIC_SCRIPT);
      expect(entry.text.en, code).not.toMatch(ARABIC_SCRIPT);
      for (const lang of LANGUAGES) expect(entry.text[lang], `${code}:${lang}`).not.toMatch(RAW_CODE);
    }
  });

  it("tells the shopkeeper the photo is safe for every reader code (Req 3.9, 3.11, 3.12)", () => {
    const readerCodes = BACKEND_ERROR_CODES.filter((c) => c.startsWith("READER_"));
    expect(readerCodes).toHaveLength(8);
    for (const code of readerCodes) {
      expect(renderErrorText(code, "en")).toContain("Your photo is safe.");
      expect(renderErrorText(code, "roman")).toContain("Aap ki tasveer mehfooz hai.");
      expect(renderErrorText(code, "ur")).toContain("آپ کی تصویر محفوظ ہے۔");
    }
  });

  it("explains blocked reminder actions in one sentence of at most 140 characters (Req 3.21)", () => {
    for (const code of ["CUSTOMER_DO_NOT_REMIND", "NO_BALANCE_DUE", "REMINDER_NOT_DRAFT", "PROOF_NOT_AVAILABLE"]) {
      for (const lang of LANGUAGES) {
        const text = renderErrorText(code, lang);
        expect(text.length, `${code}:${lang}`).toBeLessThanOrEqual(140);
        expect(text.match(/[.۔?!](\s|$)/g), `${code}:${lang}`).toHaveLength(1);
      }
    }
  });

  it("says nothing was lost for NETWORK_ERROR and that the server had a problem for 5xx (Req 3.22, 3.24)", () => {
    expect(renderErrorText("NETWORK_ERROR", "en")).toMatch(/cannot reach the ledger server.*Nothing was lost/);
    expect(renderErrorText("INTERNAL_ERROR", "en")).toContain("server had a problem");
    expect(renderErrorText("HTTP_ERROR", "en", { http_status: 503 })).toContain("server had a problem");
  });
});

describe("renderErrorText", () => {
  it("fills the photo size limit, defaulting to 10 MB", () => {
    expect(renderErrorText("IMAGE_TOO_LARGE", "en")).toBe(
      "This photo is too large (more than 10 MB). Please take another photo.",
    );
    expect(renderErrorText("IMAGE_TOO_LARGE", "ur", {}, { urduDigits: true })).toContain("۱۰");
  });

  it("drops the clause of a missing value", () => {
    expect(renderErrorText("TOO_MANY_PAGES", "en")).toBe("Too many pages were chosen. Please choose fewer pages.");
  });

  it("shows the current balance of REMINDER_STALE in Rupee_Display (Req 3.19)", () => {
    expect(renderErrorText("REMINDER_STALE", "en", { balance_paisa: 150050 })).toBe(
      "The balance changed after this draft was made; it is now Rs. 1,500.50. Please make a new draft.",
    );
    expect(renderErrorText("REMINDER_STALE", "ur", { balance_paisa: 150000 })).toContain("1,500 روپے");
    expect(renderErrorText("REMINDER_STALE", "roman", { balance_paisa: -5000 })).toContain("Rs. 50 advance");
  });

  it("uses the generic text for an unknown code and the Backend message_ur only as its Urdu detail (Req 3.5, 3.6)", () => {
    expect(renderErrorText("SOMETHING_NEW", "en")).toBe(GENERIC_ENTRY.text.en);
    const unknown = { error_code: "SOMETHING_NEW", message_ur: "نیا مسئلہ" };
    expect(errorDetailLine(unknown, "ur")).toBe("نیا مسئلہ");
    expect(errorDetailLine(unknown, "en")).toBeUndefined();
    expect(errorDetailLine({ error_code: "SOMETHING_NEW", message_ur: " " }, "ur")).toBeUndefined();
    expect(errorDetailLine({ error_code: "PAGE_NOT_FOUND", message_ur: "صفحہ نہیں ملا" }, "ur")).toBeUndefined();
  });

  it("does not treat inherited object keys as catalog codes", () => {
    expect(catalogEntry("toString")).toBeUndefined();
    expect(renderErrorText("constructor", "en")).toBe(GENERIC_ENTRY.text.en);
  });
});

describe("actionsFor", () => {
  const ctx = { screen: "review" as const };
  const kinds = (err: Parameters<typeof actionsFor>[0]) => actionsFor(err, ctx).map((a) => a.kind);

  it("offers read again with the page_id for reader errors (Req 3.9, 3.11)", () => {
    expect(actionsFor({ error_code: "READER_BUSY", page_id: "p1" }, ctx)).toEqual([{ kind: "read_again", pageId: "p1" }]);
    expect(actionsFor({ error_code: "READER_NOT_CONFIGURED", page_id: "p1" }, ctx)).toEqual([
      { kind: "read_again", pageId: "p1" },
    ]);
    expect(kinds({ error_code: "READER_TIMEOUT" })).toEqual(["retry"]);
  });

  it("offers a half-page photo and never read again for READER_TOO_MANY_ROWS (Req 3.12)", () => {
    expect(actionsFor({ error_code: "READER_TOO_MANY_ROWS", page_id: "p1" }, ctx)).toEqual([
      { kind: "new_photo", variant: "half_page" },
    ]);
  });

  it("offers open page and upload duplicate for PAGE_ALREADY_UPLOADED (Req 3.13)", () => {
    expect(actionsFor({ error_code: "PAGE_ALREADY_UPLOADED", page_id: "p9" }, ctx)).toEqual([
      { kind: "open_page", pageId: "p9" },
      { kind: "upload_duplicate" },
    ]);
  });

  it("maps page, photo, reminder and server codes to their buttons (Req 3.14 to 3.24)", () => {
    expect(kinds({ error_code: "PAGE_READ_IN_PROGRESS" })).toEqual(["check_again"]);
    expect(actionsFor({ error_code: "PAGE_ALREADY_READ", page_id: "p2" }, ctx)).toEqual([
      { kind: "open_review", pageId: "p2" },
    ]);
    for (const code of ["IMAGE_TOO_LARGE", "IMAGE_EMPTY", "IMAGE_UNSUPPORTED_FORMAT", "IMAGE_UNDECODABLE"]) {
      expect(actionsFor({ error_code: code }, ctx)).toEqual([{ kind: "new_photo", variant: "any" }]);
    }
    expect(kinds({ error_code: "DUPLICATE_ENTRY" })).toEqual(["reject_row"]);
    expect(kinds({ error_code: "REMINDER_STALE" })).toEqual(["discard_and_redraft"]);
    expect(actionsFor({ error_code: "DRAFT_ALREADY_OPEN", reminder_id: "r1" }, ctx)).toEqual([
      { kind: "open_draft", reminderId: "r1" },
    ]);
    for (const code of ["CUSTOMER_DO_NOT_REMIND", "NO_BALANCE_DUE", "REMINDER_NOT_DRAFT", "PROOF_NOT_AVAILABLE"]) {
      expect(kinds({ error_code: code })).toEqual(["back"]);
    }
    expect(kinds({ error_code: "NETWORK_ERROR" })).toEqual(["retry"]);
    expect(kinds({ error_code: "INTERNAL_ERROR" })).toEqual(["retry"]);
    expect(kinds({ error_code: "HTTP_ERROR", http_status: 502 })).toEqual(["retry"]);
    expect(kinds({ error_code: "TOTAL_MISMATCH_UNACKNOWLEDGED" })).toEqual(["ack_total_mismatch"]);
    expect(kinds({ error_code: "SOMETHING_NEW" })).toEqual(["retry"]);
  });

  it("starts the countdown only for whole seconds from 1 to 3600", () => {
    expect(countdownStart({ retry_after_seconds: 30 })).toBe(30);
    expect(countdownStart({ retry_after_seconds: 3600 })).toBe(3600);
    expect(countdownStart({ retry_after_seconds: 0 })).toBeUndefined();
    expect(countdownStart({ retry_after_seconds: 3601 })).toBeUndefined();
    expect(countdownStart({})).toBeUndefined();
  });
});
