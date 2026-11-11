import { describe, expect, it } from "vitest";
import { z } from "zod";
import * as S from "../../src/api/schemas";

const fs = (current: unknown) => ({
  current,
  ai: current,
  confidence: "high",
  unclear: false,
  edited: false,
  raw_text: null,
});

const bbox = { x_min: 0.1, y_min: 0.2, x_max: 0.5, y_max: 0.3 };
const candidate = {
  customer_id: "c1",
  customer_name: "Ali",
  score: 95,
  matched_string: "Ali",
  matched_via: "name",
};
const row = {
  row_id: "r1",
  page_id: "p1",
  line_number: 1,
  status: "proposed",
  fields: {
    date: fs("2024-11-03"),
    customer: fs("Ali"),
    item: fs("chai"),
    amount_paisa: fs(25000),
    type: fs("udhaar"),
  },
  bbox,
  crop_url: "/rows/r1.png",
  warnings: [],
  missing_fields: [],
  complete: true,
  eligible_for_confirm_all: true,
  customer_link: { customer_id: null, customer_name: null, link_status: "unresolved" },
  match: { status: "exact", candidates: [candidate] },
  entry_id: null,
  entry_status: null,
  duplicate_of_entry_ids: [],
};
const arithmetic = {
  written_total_paisa: 100,
  computed_total_paisa: 100,
  difference_paisa: 0,
  mismatch: false,
  excluded_row_count: 0,
};
const page = {
  page_id: "p1",
  status: "ready_for_review",
  page_number: 3,
  year: 2024,
  import_batch_id: null,
  schema_name: null,
  model_used: "gemini",
  fallback_used: false,
  models_tried: ["gemini"],
  arithmetic,
  warnings: [],
  last_error_code: null,
  read_attempts: 1,
  row_counts: { proposed: 1, confirmed: 0, rejected: 0 },
  created_at: "2024-11-03T10:00:00Z",
};
const customer = { id: "c1", name: "Ali", created_at: "2024-11-03T10:00:00Z", deleted: false };
const entry = {
  id: "e1",
  customer_id: "c1",
  amount_paisa: 5000,
  entry_type: "jama",
  entry_date: "2024-11-03",
  source: "manual",
  status: "confirmed",
  notes: null,
  deleted: false,
  created_at: "2024-11-03T10:00:00Z",
  confidence_amount: null,
  confidence_type: null,
  confidence_date: null,
};
const balance = {
  customer_id: "c1",
  customer_name: "Ali",
  balance_paisa: 1000,
  is_advance: false,
  days_overdue: 4,
  oldest_unpaid_date: "2024-11-01",
};
const totals = {
  written_total_paisa: 100,
  computed_total_paisa: 100,
  difference_paisa: 0,
  excluded_row_count: 0,
  status: "match",
};
const gap = {
  customer_key: "ali",
  display_name: "Ali",
  customer_id: null,
  gap_days: 30,
  last_jama_date: null,
  outstanding_paisa: 100,
};
const occurrence = { page_id: "p1", page_number: 1, line_number: 2, row_id: "r1" };
const duplicate = {
  customer_key: "ali",
  amount_paisa: 100,
  type: "udhaar",
  date: "2024-11-03",
  occurrences: [occurrence],
};
const report = {
  page_id: "p1",
  page_number: 1,
  import_id: "i1",
  revision: 1,
  generated_at: "2024-11-03T10:00:00Z",
  reference_date: null,
  model_used: null,
  totals,
  suspicious_gaps: [gap],
  duplicate_lines: [duplicate],
};
const share = {
  share_link: "https://wa.me/1",
  share_text: "hi",
  proof_url: null,
  proof_filename: null,
  proof_content_type: null,
};
const reminder = {
  reminder_id: "m1",
  customer_id: "c1",
  customer_name: "Ali",
  status: "draft",
  language: "urdu",
  direction: "rtl",
  shop_name: null,
  include_proof_note: true,
  message_text: "salam",
  balance_paisa: 1000,
  oldest_unpaid_date: "2024-11-01",
  days_overdue: 4,
  proof_available: false,
  proof_url: null,
  proof_filename: null,
  share_link: null,
  share,
  approved_at: null,
  delivery: null,
  created_at: "2024-11-03T10:00:00Z",
};
const answer = {
  intent: { kind: "customer_balance", customer_name: "Ali" },
  parser_used: "fallback",
  match_status: "exact",
  answer_language: "english",
  direction: "ltr",
  answer_text: "Ali owes 10",
  balance_paisa: 1000,
  items: [],
  candidates: [],
};

type Case = [name: string, schema: z.ZodType, valid: unknown, drifted: unknown];
const retype = (o: object, k: string, v: unknown) => ({ ...o, [k]: v });
const without = (o: Record<string, unknown>, k: string) => {
  const { [k]: _omit, ...rest } = o;
  return rest;
};

const cases: Case[] = [
  ["RowFields", S.RowFields, row.fields, retype(row.fields, "amount_paisa", fs(1.5))],
  ["BBox", S.BBox, bbox, retype(bbox, "x_min", "0.1")],
  ["MatchCandidate", S.MatchCandidate, candidate, retype(candidate, "score", "95")],
  ["MatchResult", S.MatchResult, row.match, retype(row.match, "status", "maybe")],
  ["PageRow", S.PageRow, row, retype(row, "line_number", "1")],
  ["Notice", S.Notice, { code: "X", message: "m", message_ur: "u" }, { code: "X", message: "m" }],
  ["RowEditResponse", S.RowEditResponse, { ...row, notices: [] }, retype(row, "status", "gone")],
  ["Arithmetic", S.Arithmetic, arithmetic, retype(arithmetic, "difference_paisa", 0.5)],
  ["Page", S.Page, page, retype(page, "status", "bogus")],
  ["PageWithRows", S.PageWithRows, { ...page, rows: [row] }, { ...page, rows: [retype(row, "crop_url", 1)] }],
  [
    "paginated",
    S.paginated(S.Customer),
    { items: [customer], total: 1, limit: 50, offset: 0 },
    { items: [customer], total: "1", limit: 50, offset: 0 },
  ],
  [
    "CustomerActionResponse",
    S.CustomerActionResponse,
    { row, customer_id: "c1", customer_created: false, alias_saved: false },
    { row, customer_id: "c1", customer_created: "no", alias_saved: false },
  ],
  [
    "ConfirmAllResponse",
    S.ConfirmAllResponse,
    { confirmed: ["r1"], skipped: [{ row_id: "r2", reason: "UNCLEAR_FIELD" }], confirmed_count: 1, skipped_count: 1 },
    { confirmed: ["r1"], skipped: [{ row_id: "r2" }], confirmed_count: 1, skipped_count: 1 },
  ],
  ["Customer", S.Customer, customer, retype(customer, "deleted", "false")],
  ["Entry", S.Entry, entry, retype(entry, "amount_paisa", 50.5)],
  ["Balance", S.Balance, balance, retype(balance, "balance_paisa", "1000")],
  [
    "MonthlySummary",
    S.MonthlySummary,
    {
      year: 2024,
      month: 11,
      customer_id: null,
      udhaar_total_paisa: 10,
      jama_total_paisa: 5,
      net_change_paisa: 5,
      total_outstanding_paisa: 5,
    },
    {
      year: 2024,
      month: 11,
      customer_id: null,
      udhaar_total_paisa: 10,
      jama_total_paisa: 5,
      net_change_paisa: 5,
      total_outstanding_paisa: 1e300,
    },
  ],
  [
    "AuditRecord",
    S.AuditRecord,
    {
      id: "a1",
      action_type: "edit",
      record_id: "e1",
      record_type: "entry",
      actor: "shopkeeper",
      timestamp: "2024-11-03T10:00:00Z",
      snapshot_before: null,
      snapshot_after: "{}",
    },
    { id: "a1", action_type: "edit", record_id: "e1", record_type: "entry", actor: "s", timestamp: 5 },
  ],
  [
    "Import",
    S.Import,
    {
      import_id: "i1",
      status: "completed",
      year: null,
      created_at: "2024-11-03T10:00:00Z",
      counts: { queued: 1 },
      pages: [{ page_id: "p1", page_number: 1, status: "queued", last_error_code: null }],
      rejected_files: [{ position: 2, error_code: "BAD", page_id: null }],
    },
    {
      import_id: "i1",
      status: "done",
      year: null,
      created_at: "2024-11-03T10:00:00Z",
      counts: {},
      pages: [],
      rejected_files: [],
    },
  ],
  ["Totals", S.Totals, totals, retype(totals, "status", "ok")],
  ["Gap", S.Gap, gap, retype(gap, "gap_days", "30")],
  ["Occurrence", S.Occurrence, occurrence, without(occurrence, "row_id")],
  ["Duplicate", S.Duplicate, duplicate, retype(duplicate, "amount_paisa", 1.5)],
  ["AuditReport", S.AuditReport, report, retype(report, "revision", "1")],
  [
    "RegenerateReports",
    S.RegenerateReports,
    { import_id: "i1", reference_date: null, reports: [report] },
    { import_id: "i1", reference_date: null, reports: [retype(report, "totals", null)] },
  ],
  [
    "ReminderSettings",
    S.ReminderSettings,
    { customer_id: "c1", do_not_remind: false, phone: null, has_phone: false },
    { customer_id: "c1", do_not_remind: "false", phone: null, has_phone: false },
  ],
  ["Share", S.Share, share, retype(share, "proof_content_type", "image/jpeg")],
  ["Reminder", S.Reminder, reminder, retype(reminder, "balance_paisa", 10.5)],
  [
    "Candidate",
    S.Candidate,
    {
      customer_id: "c1",
      customer_name: "Ali",
      balance_paisa: 10,
      oldest_unpaid_date: "2024-11-01",
      days_overdue: 2,
      has_phone: true,
      do_not_remind: false,
      proof_available: false,
      last_approved_at: null,
      open_draft_id: null,
    },
    { customer_id: "c1", customer_name: "Ali", balance_paisa: 10, oldest_unpaid_date: null },
  ],
  ["QueryAnswer", S.QueryAnswer, answer, retype(answer, "balance_paisa", 10.5)],
];

describe("API schemas", () => {
  it.each(cases)("%s accepts a valid sample", (_n, schema, valid) => {
    expect(schema.safeParse(valid).success).toBe(true);
  });

  it.each(cases)("%s rejects a drifted sample", (_n, schema, _v, drifted) => {
    expect(schema.safeParse(drifted).success).toBe(false);
  });

  it("strips unknown keys instead of failing", () => {
    const parsed = S.Customer.parse({ ...customer, extra: 1 });
    expect(parsed).not.toHaveProperty("extra");
  });

  it("Paisa rejects floats, unsafe integers and strings", () => {
    expect(S.Paisa.safeParse(1.5).success).toBe(false);
    expect(S.Paisa.safeParse(Number.MAX_SAFE_INTEGER + 2).success).toBe(false);
    expect(S.Paisa.safeParse("5").success).toBe(false);
    expect(S.Paisa.safeParse(0).success).toBe(true);
  });

  it("RowEditResponse defaults notices to an empty list", () => {
    expect(S.RowEditResponse.parse(row).notices).toEqual([]);
  });
});
