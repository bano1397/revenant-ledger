import { describe, expect, it } from "vitest";
import type { ZodType } from "zod";
import * as S from "./schemas";

// One valid sample and one drifted sample (a retyped field) per Backend schema.
// Samples mirror backend/app/schemas/*.py.

type Json = Record<string, unknown>;

const ts = "2025-11-03T10:15:00";

const fieldOf = (current: unknown): Json => ({
  current,
  ai: current,
  confidence: "high",
  unclear: false,
  edited: false,
  raw_text: null,
});

const rowFields: Json = {
  date: fieldOf("2025-11-03"),
  customer: fieldOf("Ali"),
  item: fieldOf("doodh"),
  amount_paisa: fieldOf(25000),
  type: fieldOf("udhaar"),
};

const bbox: Json = { x_min: 0.1, y_min: 0.2, x_max: 0.9, y_max: 0.3 };

const candidate: Json = {
  customer_id: "c1",
  customer_name: "Ali",
  score: 95,
  matched_string: "Ali",
  matched_via: "name",
};

const matchResult: Json = {
  status: "probable",
  candidates: [candidate],
  suggestion: { suggestion: "new_customer", proposed_name: "Ali" },
};

const pageRow: Json = {
  row_id: "r1",
  page_id: "p1",
  line_number: 1,
  status: "proposed",
  fields: rowFields,
  bbox,
  crop_url: "/pages/p1/rows/r1/crop",
  warnings: [],
  missing_fields: [],
  complete: true,
  eligible_for_confirm_all: true,
  customer_link: { customer_id: null, customer_name: null, link_status: "unresolved" },
  match: matchResult,
  entry_id: null,
  entry_status: null,
  duplicate_of_entry_ids: [],
};

const notice: Json = { code: "CORRECTION_LOG_FAILED", message: "m", message_ur: "م" };

const arithmetic: Json = {
  written_total_paisa: 50000,
  computed_total_paisa: 45000,
  difference_paisa: 5000,
  mismatch: true,
  excluded_row_count: 0,
};

const page: Json = {
  page_id: "p1",
  status: "ready_for_review",
  page_number: 4,
  year: 2025,
  import_batch_id: null,
  schema_name: "basic",
  model_used: "gemini-2.5-flash",
  fallback_used: false,
  models_tried: ["gemini-2.5-flash"],
  arithmetic,
  warnings: [],
  last_error_code: null,
  read_attempts: 1,
  row_counts: { proposed: 1, confirmed: 0, rejected: 0 },
  created_at: ts,
};

const customer: Json = { id: "c1", name: "علی", created_at: ts, deleted: false };

const entry: Json = {
  id: "e1",
  customer_id: "c1",
  amount_paisa: 25000,
  entry_type: "jama",
  entry_date: "2025-11-03",
  source: "photo",
  status: "confirmed",
  notes: null,
  deleted: false,
  created_at: ts,
  confidence_amount: "high",
  confidence_type: "medium",
  confidence_date: null,
};

const balance: Json = {
  customer_id: "c1",
  customer_name: "Ali",
  balance_paisa: -1500,
  is_advance: true,
  days_overdue: 0,
  oldest_unpaid_date: null,
};

const summary: Json = {
  year: 2025,
  month: 11,
  customer_id: null,
  udhaar_total_paisa: 100000,
  jama_total_paisa: 40000,
  net_change_paisa: 60000,
  total_outstanding_paisa: 90000,
};

const auditRecord: Json = {
  id: "a1",
  action_type: "update",
  record_id: "e1",
  record_type: "entry",
  actor: "shopkeeper",
  timestamp: ts,
  snapshot_before: "{}",
  snapshot_after: null,
};

const importRead: Json = {
  import_id: "i1",
  status: "completed_with_errors",
  year: 2024,
  created_at: ts,
  counts: { ready_for_review: 2, pending_read: 1 },
  pages: [{ page_id: "p1", page_number: 1, status: "ready_for_review", last_error_code: null }],
  rejected_files: [{ position: 3, error_code: "IMAGE_EMPTY", page_id: null }],
};

const totals: Json = {
  written_total_paisa: null,
  computed_total_paisa: 45000,
  difference_paisa: null,
  excluded_row_count: 0,
  status: "no_written_total",
};

const gap: Json = {
  customer_key: "ali",
  display_name: "Ali",
  customer_id: null,
  gap_days: 75,
  last_jama_date: "2024-08-01",
  outstanding_paisa: 120000,
};

const occurrence: Json = { page_id: "p1", page_number: null, line_number: 2, row_id: "r2" };

const duplicate: Json = {
  customer_key: "ali",
  amount_paisa: 5000,
  type: "udhaar",
  date: "2024-08-01",
  occurrences: [occurrence, { ...occurrence, line_number: 3, row_id: "r3" }],
};

const auditReport: Json = {
  page_id: "p1",
  page_number: 1,
  import_id: "i1",
  revision: 1,
  generated_at: ts,
  reference_date: "2024-12-31",
  model_used: null,
  totals,
  suspicious_gaps: [gap],
  duplicate_lines: [duplicate],
};

const share: Json = {
  share_link: "https://wa.me/923001234567?text=salam",
  share_text: "salam",
  proof_url: "/reminders/m1/proof",
  proof_filename: "proof.png",
  proof_content_type: "image/png",
};

const reminder: Json = {
  reminder_id: "m1",
  customer_id: "c1",
  customer_name: "Ali",
  status: "approved",
  language: "urdu",
  direction: "rtl",
  shop_name: null,
  include_proof_note: true,
  message_text: "السلام علیکم",
  balance_paisa: 120000,
  oldest_unpaid_date: "2025-08-01",
  days_overdue: 94,
  proof_available: true,
  proof_url: "/reminders/m1/proof",
  proof_filename: "proof.png",
  share_link: "https://wa.me/923001234567?text=salam",
  share,
  approved_at: ts,
  delivery: "manual_share",
  created_at: ts,
};

const reminderCandidate: Json = {
  customer_id: "c1",
  customer_name: "Ali",
  balance_paisa: 120000,
  oldest_unpaid_date: "2025-08-01",
  days_overdue: 94,
  has_phone: false,
  do_not_remind: false,
  proof_available: true,
  last_approved_at: null,
  open_draft_id: null,
};

const queryAnswer: Json = {
  intent: { kind: "customer_balance", customer_name: "Ali" },
  parser_used: "fallback",
  match_status: "exact",
  answer_language: "roman_urdu",
  direction: "ltr",
  answer_text: "Ali ka udhaar Rs. 1,200 hai",
  message_ur: null,
  candidates: [],
  customer_id: "c1",
  customer_name: "Ali",
  balance_paisa: 120000,
  is_advance: false,
  days_overdue: 94,
  oldest_unpaid_date: "2025-08-01",
  total_outstanding_paisa: null,
  customer_count: null,
  items: [],
};

interface Case {
  name: string;
  schema: ZodType;
  valid: unknown;
  drifted: unknown;
}

// Deep copy of `valid` with one field retyped by `mutate`.
const drift = (valid: Json, mutate: (s: Json) => void): Json => {
  const copy = structuredClone(valid);
  mutate(copy);
  return copy;
};

const c = (name: string, schema: ZodType, valid: Json, mutate: (s: Json) => void): Case => ({
  name,
  schema,
  valid,
  drifted: drift(valid, mutate),
});

const cases: Case[] = [
  { name: "Confidence", schema: S.Confidence, valid: "low", drifted: "unknown" },
  c("RowFields", S.RowFields, rowFields, (s) => ((s.amount_paisa as Json).current = "250")),
  c("BBox", S.BBox, bbox, (s) => (s.x_min = "0.1")),
  c("MatchResult", S.MatchResult, matchResult, (s) => (s.status = "maybe")),
  c("PageRow", S.PageRow, pageRow, (s) => (s.line_number = "1")),
  c("Notice", S.Notice, notice, (s) => (s.message_ur = null)),
  c("RowEditResponse", S.RowEditResponse, { ...pageRow, notices: [notice] }, (s) => (s.notices = "none")),
  c("Arithmetic", S.Arithmetic, arithmetic, (s) => (s.difference_paisa = 50.5)),
  c("Page", S.Page, page, (s) => (s.fallback_used = "no")),
  c("PageWithRows", S.PageWithRows, { ...page, rows: [pageRow] }, (s) => (s.rows = [{ ...pageRow, status: 1 }])),
  c("paginated(PageRow)", S.paginated(S.PageRow), { items: [pageRow], total: 1, limit: 200, offset: 0 }, (s) => (s.total = "1")),
  c("CustomerActionResponse", S.CustomerActionResponse, { row: pageRow, customer_id: "c1", customer_created: true, alias_saved: false }, (s) => (s.customer_created = 1)),
  c("ConfirmAllResponse", S.ConfirmAllResponse, { confirmed: ["r1"], skipped: [{ row_id: "r2", reason: "UNCLEAR_FIELD" }], confirmed_count: 1, skipped_count: 1 }, (s) => (s.confirmed_count = 1.5)),
  c("Customer", S.Customer, customer, (s) => (s.deleted = "false")),
  c("Entry", S.Entry, entry, (s) => (s.amount_paisa = "25000")),
  c("Balance", S.Balance, balance, (s) => (s.balance_paisa = -15.5)),
  c("MonthlySummary", S.MonthlySummary, summary, (s) => (s.month = "11")),
  c("AuditRecord", S.AuditRecord, auditRecord, (s) => (s.snapshot_before = {})),
  c("Import", S.Import, importRead, (s) => (s.status = "done")),
  c("Totals", S.Totals, totals, (s) => (s.computed_total_paisa = "45000")),
  c("Gap", S.Gap, gap, (s) => (s.gap_days = null)),
  c("Occurrence", S.Occurrence, occurrence, (s) => (s.row_id = 2)),
  c("Duplicate", S.Duplicate, duplicate, (s) => (s.type = "credit")),
  c("AuditReport", S.AuditReport, auditReport, (s) => (s.revision = "1")),
  c("RegenerateReports", S.RegenerateReports, { import_id: "i1", reference_date: null, reports: [auditReport] }, (s) => (s.reports = auditReport)),
  c("ReminderSettings", S.ReminderSettings, { customer_id: "c1", do_not_remind: false, phone: null, has_phone: false }, (s) => (s.has_phone = null)),
  c("Share", S.Share, share, (s) => (s.proof_content_type = "image/jpeg")),
  c("Reminder", S.Reminder, reminder, (s) => (s.days_overdue = "94")),
  c("Candidate", S.Candidate, reminderCandidate, (s) => (s.has_phone = "yes")),
  c("QueryAnswer", S.QueryAnswer, queryAnswer, (s) => (s.answer_text = null)),
];

describe("Backend response schemas", () => {
  it.each(cases)("$name accepts a valid sample", ({ schema, valid }) => {
    expect(schema.safeParse(valid).success).toBe(true);
  });

  it.each(cases)("$name rejects a drifted sample", ({ schema, drifted }) => {
    expect(schema.safeParse(drifted).success).toBe(false);
  });
});

describe("schema details", () => {
  it("Paisa accepts safe integers only", () => {
    expect(S.Paisa.safeParse(Number.MAX_SAFE_INTEGER).success).toBe(true);
    expect(S.Paisa.safeParse(-25000).success).toBe(true);
    expect(S.Paisa.safeParse(Number.MAX_SAFE_INTEGER + 1).success).toBe(false);
    expect(S.Paisa.safeParse(100.5).success).toBe(false);
    expect(S.Paisa.safeParse("100").success).toBe(false);
  });

  it("strips unknown keys so an added Backend field does not break parsing", () => {
    const parsed = S.Customer.parse({ ...customer, extra: 1 });
    expect(parsed).toEqual(customer);
  });

  it("RowEditResponse defaults notices to an empty list", () => {
    expect(S.RowEditResponse.parse(pageRow).notices).toEqual([]);
  });

  it("an unclear field keeps a null value", () => {
    const fields = structuredClone(rowFields);
    fields.amount_paisa = { ...fieldOf(null), confidence: "low", unclear: true, raw_text: "2?0" };
    expect(S.RowFields.safeParse(fields).success).toBe(true);
  });

  it("QueryAnswer fills optional fields when the Backend omits them", () => {
    const parsed = S.QueryAnswer.parse({
      intent: { kind: "unknown" },
      parser_used: "gemini",
      answer_language: "english",
      direction: "ltr",
      answer_text: "Sorry",
    });
    expect(parsed.candidates).toEqual([]);
    expect(parsed.items).toEqual([]);
  });
});
