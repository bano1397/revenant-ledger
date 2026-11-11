/**
 * The one module of Mock_Backend fixtures, shared by Vitest and Playwright
 * (Requirement 18.11).
 *
 * The data live in `data/*.json` so `scripts/check-fixture-contract.py` can
 * check them against the real pydantic models. They were produced by
 * `generate-data.py` with the real Backend helpers (message catalog, reminder
 * message builder, query answer texts, FIFO, share link). Every file is parsed
 * here with the live zod schemas, so a drift between the Frontend types and
 * the Backend shapes fails on import.
 *
 * File -> Backend model:
 *   page.json                 PageWithRows (POST /pages, GET /pages/{id}/rows items)
 *   pages.json                Paginated[PageRead]           (GET /pages)
 *   customers.json            list[CustomerRead]            (GET /customers, bare array)
 *   entries.json              list[EntryRead]               (GET /entries, bare array)
 *   balances.json             list[BalanceRecord]           (GET /balances, bare array)
 *   summary.json              MonthlySummary                (GET /summary?year=2025&month=11)
 *   audit-records.json        list[AuditRecordRead]
 *   reminder-settings.json    {customer_id: ReminderSettingsRead}
 *   reminder-candidates.json  Paginated[CandidateRead]
 *   reminder-draft.json       ReminderRead (status draft)
 *   reminder-approved.json    ReminderRead (status approved)
 *   queries.json              {name: {request: QueryRequest, answer: QueryAnswer}}
 *   import.json               ImportRead
 *   audit-report.json         AuditReportRead
 *   errors.json               {name: {status, body: ErrorResponse + pass-through keys, headers?}}
 *   notices.json              {code: Notice}
 *   images.json               base64 PNG bytes (not a Backend model)
 */
import { z } from "zod";
import * as S from "../../src/api/schemas";
import auditRecordsJson from "./data/audit-records.json" with { type: "json" };
import auditReportJson from "./data/audit-report.json" with { type: "json" };
import balancesJson from "./data/balances.json" with { type: "json" };
import customersJson from "./data/customers.json" with { type: "json" };
import entriesJson from "./data/entries.json" with { type: "json" };
import errorsJson from "./data/errors.json" with { type: "json" };
import imagesJson from "./data/images.json" with { type: "json" };
import importJson from "./data/import.json" with { type: "json" };
import noticesJson from "./data/notices.json" with { type: "json" };
import pageJson from "./data/page.json" with { type: "json" };
import pagesJson from "./data/pages.json" with { type: "json" };
import queriesJson from "./data/queries.json" with { type: "json" };
import approvedJson from "./data/reminder-approved.json" with { type: "json" };
import candidatesJson from "./data/reminder-candidates.json" with { type: "json" };
import draftJson from "./data/reminder-draft.json" with { type: "json" };
import settingsJson from "./data/reminder-settings.json" with { type: "json" };
import summaryJson from "./data/summary.json" with { type: "json" };

/** A real Backend error body: `{error_code, message}` plus pass-through keys. */
export const ErrorBody = z.looseObject({
  error_code: z.string(),
  message: z.string(),
  message_ur: z.string().optional(),
  page_id: z.string().optional(),
  retry_after_seconds: z.number().int().optional(),
  missing_fields: z.array(z.string()).optional(),
  rejected_files: z
    .array(z.object({ position: z.number().int(), error_code: z.string(), page_id: z.string().nullable() }))
    .optional(),
  reminder_id: z.string().optional(),
  balance_paisa: S.Paisa.optional(),
});
export type ErrorBody = z.infer<typeof ErrorBody>;

export const ErrorFixture = z.object({
  status: z.number().int().min(400).max(599),
  body: ErrorBody,
  headers: z.record(z.string(), z.string()).optional(),
});
export type ErrorFixture = z.infer<typeof ErrorFixture>;

export const QueryFixture = z.object({
  request: z.object({
    text: z.string(),
    answer_language: z.enum(["urdu", "roman_urdu", "english"]),
    customer_id: z.string().optional(),
  }),
  answer: S.QueryAnswer,
});
export type QueryFixture = z.infer<typeof QueryFixture>;

const Base64Png = z.string().regex(/^iVBORw0KGgo[A-Za-z0-9+/]*={0,2}$/);
export const Images = z.object({ page_image: Base64Png, crop: Base64Png, proof: Base64Png });

/** Each data file with the schema that must parse it. */
export const DATA_FILES = {
  "page.json": { schema: S.PageWithRows, data: pageJson as unknown },
  "pages.json": { schema: S.paginated(S.Page), data: pagesJson as unknown },
  "customers.json": { schema: z.array(S.Customer), data: customersJson as unknown },
  "entries.json": { schema: z.array(S.Entry), data: entriesJson as unknown },
  "balances.json": { schema: z.array(S.Balance), data: balancesJson as unknown },
  "summary.json": { schema: S.MonthlySummary, data: summaryJson as unknown },
  "audit-records.json": { schema: z.array(S.AuditRecord), data: auditRecordsJson as unknown },
  "reminder-settings.json": { schema: z.record(z.string(), S.ReminderSettings), data: settingsJson as unknown },
  "reminder-candidates.json": { schema: S.paginated(S.Candidate), data: candidatesJson as unknown },
  "reminder-draft.json": { schema: S.Reminder, data: draftJson as unknown },
  "reminder-approved.json": { schema: S.Reminder, data: approvedJson as unknown },
  "queries.json": { schema: z.record(z.string(), QueryFixture), data: queriesJson as unknown },
  "import.json": { schema: S.Import, data: importJson as unknown },
  "audit-report.json": { schema: S.AuditReport, data: auditReportJson as unknown },
  "errors.json": { schema: z.record(z.string(), ErrorFixture), data: errorsJson as unknown },
  "notices.json": { schema: z.record(z.string(), S.Notice), data: noticesJson as unknown },
  "images.json": { schema: Images, data: imagesJson as unknown },
} as const;

/** All Mock_Backend fixtures, typed by the live zod schemas. */
export const fixtures = {
  page: S.PageWithRows.parse(pageJson),
  pages: S.paginated(S.Page).parse(pagesJson),
  customers: z.array(S.Customer).parse(customersJson),
  entries: z.array(S.Entry).parse(entriesJson),
  balances: z.array(S.Balance).parse(balancesJson),
  summary: S.MonthlySummary.parse(summaryJson),
  auditRecords: z.array(S.AuditRecord).parse(auditRecordsJson),
  reminderSettings: z.record(z.string(), S.ReminderSettings).parse(settingsJson),
  reminderCandidates: S.paginated(S.Candidate).parse(candidatesJson),
  reminderDraft: S.Reminder.parse(draftJson),
  reminderApproved: S.Reminder.parse(approvedJson),
  queries: z.record(z.string(), QueryFixture).parse(queriesJson),
  importRecord: S.Import.parse(importJson),
  auditReport: S.AuditReport.parse(auditReportJson),
  errors: z.record(z.string(), ErrorFixture).parse(errorsJson),
  notices: z.record(z.string(), S.Notice).parse(noticesJson),
  images: Images.parse(imagesJson),
};
export type Fixtures = typeof fixtures;

/** The reference "today" of the fixtures (days_overdue is measured to this date). */
export const MOCK_TODAY = "2025-11-20";
/** The clock the Mock_Backend uses for new timestamps. */
export const MOCK_NOW = "2025-11-20T12:00:00Z";

/** Ids that tests refer to by name. */
export const ids = {
  page: "page-0001",
  rowClean: "row-0001-1",
  rowLowAmount: "row-0001-2",
  rowUnclear: "row-0001-3",
  rowUnresolved: "row-0001-4",
  importId: "import-0001",
  auditReportPage: "page-0101",
  reminderApproved: "rem-0001",
  reminderDraft: "rem-0002",
  customerAli: "cust-ali",
  customerAdvance: "cust-farah",
  customerZero: "cust-usman",
} as const;

/** Decode one of the bundled PNGs. */
export function pngBytes(name: keyof Fixtures["images"]): Uint8Array<ArrayBuffer> {
  const binary = atob(fixtures.images[name]);
  const out = new Uint8Array(binary.length);
  for (let i = 0; i < binary.length; i += 1) out[i] = binary.charCodeAt(i);
  return out;
}

/** A deep copy, so callers can never mutate the shared fixtures. */
export function copy<T>(value: T): T {
  return JSON.parse(JSON.stringify(value)) as T;
}
