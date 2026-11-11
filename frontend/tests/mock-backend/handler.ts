/**
 * Mock_Backend request handler, shared by the Vitest transport and (later)
 * the Node http server used by Playwright and Lighthouse. Transport-agnostic:
 * it takes a parsed request and returns a status plus JSON or bytes, or
 * `undefined` for a route the real Backend does not have.
 *
 * It answers with the real Backend shapes, status codes and error bodies
 * (backend/app/routers/*.py). Writes change the mutable MockState, so a run
 * progresses: confirm creates an Entry, edit changes a row, approve changes a
 * reminder, and balances, summary and candidates are recomputed from the
 * entries (FIFO as in backend/app/services/balance.py).
 *
 * Known simplifications: row date edits accept only YYYY-MM-DD; the name
 * matcher is exact-or-token based; POST /pages always returns the one
 * reviewable page.
 */
import type {
  AuditRecord,
  AuditReport,
  Balance,
  Candidate,
  Customer,
  Entry,
  Import,
  MatchResult,
  Page,
  PageRow,
  PageWithRows,
  QueryAnswer,
  Reminder,
  ReminderSettings,
} from "../../src/api/schemas";
import { MOCK_NOW, MOCK_TODAY, copy, fixtures, pngBytes, type ErrorBody } from "./fixtures";
import { answerTexts, buildReminderMessage, proofFilename, shareLink, type AnswerLang, type AnswerText } from "./texts";

// ------------------------------------------------------------------ types

export interface MockFile {
  filename: string;
  contentType: string;
  size: number;
}
export type FormValue = string | MockFile;
/** A multipart body: every field name maps to its values in order. */
export type FormBody = Record<string, FormValue[]>;

export interface MockRequest {
  method: string;
  path: string;
  query: Record<string, string>;
  body: unknown;
  bodyKind: "json" | "form" | "none";
  /** Request Content-Type, if the caller knows it. */
  contentType?: string;
}

export interface MockResponse {
  status: number;
  headers?: Record<string, string>;
  json?: unknown;
  bytes?: Uint8Array<ArrayBuffer>;
  contentType?: string;
}

/** A one-shot answer a test queues for the next matching request. */
export interface QueuedResponse {
  method: string;
  path: string;
  response: MockResponse;
}

export interface MockState {
  today: string;
  now: string;
  page: PageWithRows;
  pages: Page[];
  customers: Customer[];
  entries: Entry[];
  auditRecords: AuditRecord[];
  settings: Record<string, ReminderSettings>;
  reminders: Reminder[];
  importRecord: Import;
  auditReport: AuditReport;
  seq: number;
  queued: QueuedResponse[];
  log: MockRequest[];
}

/** A fresh, independent state built from the fixtures. */
export function createMockState(): MockState {
  return {
    today: MOCK_TODAY,
    now: MOCK_NOW,
    page: copy(fixtures.page),
    pages: copy(fixtures.pages.items),
    customers: copy(fixtures.customers),
    entries: copy(fixtures.entries),
    auditRecords: copy(fixtures.auditRecords),
    settings: copy(fixtures.reminderSettings),
    reminders: copy([fixtures.reminderApproved, fixtures.reminderDraft]),
    importRecord: copy(fixtures.importRecord),
    auditReport: copy(fixtures.auditReport),
    seq: 0,
    queued: [],
    log: [],
  };
}

// ------------------------------------------------------------------ responses

const IMAGE_HEADERS = { "Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff" };

const ok = (json: unknown, status = 200): MockResponse => ({ status, json });

/** The recorded Backend error `name` (see data/errors.json), with optional extra body keys. */
export function errorResponse(name: string, patch: Partial<ErrorBody> = {}): MockResponse {
  const fx = fixtures.errors[name];
  if (fx === undefined) throw new Error(`Mock_Backend has no error fixture "${name}"`);
  return { status: fx.status, json: { ...copy(fx.body), ...patch }, headers: fx.headers && { ...fx.headers } };
}

/** A FastAPI request-validation error outside the page-review prefixes (no message_ur). */
const ledgerValidation = (field: string): MockResponse => ({
  status: 422,
  json: { error_code: "VALIDATION_ERROR", message: `Field '${field}' is invalid` },
});

function rowIncomplete(missing: string[]): MockResponse {
  const list = missing.join(", ");
  return errorResponse("ROW_INCOMPLETE", {
    message: `This row is incomplete, fill in: ${list}`,
    message_ur: `یہ سطر مکمل نہیں ہے، یہ معلومات پُر کریں: ${list}`,
    missing_fields: missing,
  });
}

// ------------------------------------------------------------------ small helpers

const MIN_PAISA = 1;
const MAX_PAISA = 999_999_999_999;
const ISO_DATE = /^[0-9]{4}-[0-9]{2}-[0-9]{2}$/;
const IMAGE_TYPES = new Set(["image/jpeg", "image/png", "image/webp"]);
const MAX_IMAGE_BYTES = 10_485_760;
const MAX_IMPORT_FILES = 30;
const MAX_IMPORT_BYTES = 104_857_600;

const isObject = (v: unknown): v is Record<string, unknown> =>
  typeof v === "object" && v !== null && !Array.isArray(v);

const isFile = (v: FormValue | undefined): v is MockFile => typeof v === "object" && v !== null;

function isIsoDate(text: string): boolean {
  if (!ISO_DATE.test(text)) return false;
  const [y, m, d] = text.split("-").map(Number);
  const t = new Date(Date.UTC(y, m - 1, d));
  return t.getUTCFullYear() === y && t.getUTCMonth() === m - 1 && t.getUTCDate() === d;
}

function daysBetween(fromIso: string, toIso: string): number {
  const ms = (iso: string) => {
    const [y, m, d] = iso.split("-").map(Number);
    return Date.UTC(y, m - 1, d);
  };
  return Math.round((ms(toIso) - ms(fromIso)) / 86_400_000);
}

function nextId(state: MockState, prefix: string): string {
  state.seq += 1;
  return `${prefix}-m${String(state.seq).padStart(3, "0")}`;
}

/** Python-like string order (code points), used where the Backend sorts by name. */
const cmp = (a: string, b: string): number => (a < b ? -1 : a > b ? 1 : 0);

type Paging = { limit: number; offset: number };

/** `limit` 1..200 (default 50), `offset` >= 0 (default 0), raw digit strings only (F7). */
function paging(query: Record<string, string>): Paging | MockResponse {
  const parse = (raw: string | undefined, dflt: number) =>
    raw === undefined ? dflt : /^[0-9]+$/.test(raw) ? Number(raw) : NaN;
  const limit = parse(query.limit, 50);
  const offset = parse(query.offset, 0);
  if (!(limit >= 1 && limit <= 200) || !(offset >= 0)) return errorResponse("INVALID_PAGINATION");
  return { limit, offset };
}

const isResponse = (v: unknown): v is MockResponse => isObject(v) && typeof v.status === "number";

function paginate<T>(items: T[], p: Paging) {
  return { items: items.slice(p.offset, p.offset + p.limit), total: items.length, limit: p.limit, offset: p.offset };
}

const formValues = (req: MockRequest, name: string): FormValue[] =>
  req.bodyKind === "form" && isObject(req.body) ? ((req.body as FormBody)[name] ?? []) : [];

const formText = (req: MockRequest, name: string): string | undefined => {
  const v = formValues(req, name)[0];
  return typeof v === "string" && v.trim() !== "" ? v : undefined;
};

// ------------------------------------------------------------------ customers and matching

const nameKey = (s: string) => s.trim().toLowerCase().replace(/\s+/g, " ");

function activeCustomer(state: MockState, id: unknown): Customer | undefined {
  return state.customers.find((c) => c.id === id && !c.deleted);
}

/** Exact Name_Key match, else every written token found in the name (score 90). */
export function matchName(text: string | null, state: MockState): MatchResult {
  if (text === null || text.trim() === "") return { status: "none", candidates: [], suggestion: null };
  const key = nameKey(text);
  const active = state.customers
    .filter((c) => !c.deleted)
    .sort((a, b) => cmp(a.created_at, b.created_at) || cmp(a.id, b.id));
  const cand = (c: Customer, score: number) => ({
    customer_id: c.id,
    customer_name: c.name,
    score,
    matched_string: c.name,
    matched_via: "name" as const,
  });
  const exact = active.filter((c) => nameKey(c.name) === key);
  if (exact.length === 1) return { status: "exact", candidates: [cand(exact[0], 100)], suggestion: null };
  if (exact.length > 1) return { status: "ambiguous", candidates: exact.map((c) => cand(c, 100)), suggestion: null };
  const tokens = key.split(" ");
  const partial = active.filter((c) => {
    const nameTokens = nameKey(c.name).split(" ");
    return tokens.every((t) => nameTokens.includes(t));
  });
  if (partial.length === 0)
    return { status: "none", candidates: [], suggestion: { suggestion: "new_customer", proposed_name: text.trim() } };
  return {
    status: partial.length === 1 ? "probable" : "ambiguous",
    candidates: partial.slice(0, 5).map((c) => cand(c, 90)),
    suggestion: null,
  };
}

// ------------------------------------------------------------------ rows and pages

const FIELDS = ["date", "customer", "item", "amount_paisa", "type"] as const;
type FieldName = (typeof FIELDS)[number];

function missingFields(row: PageRow): string[] {
  const f = row.fields;
  const missing: string[] = [];
  if (f.date.current === null) missing.push("date");
  if (row.customer_link.customer_id === null) missing.push("customer");
  if (f.amount_paisa.current === null || f.amount_paisa.current <= 0) missing.push("amount_paisa");
  if (f.type.current === null) missing.push("type");
  return missing;
}

/** First reason confirm-all skips a row (backend/app/services/row_rules.py). */
function ineligibleReason(row: PageRow): string | null {
  const missing = missingFields(row);
  if (missing.some((m) => m !== "customer")) return "ROW_INCOMPLETE";
  if (missing.includes("customer")) return "CUSTOMER_UNRESOLVED";
  if (FIELDS.some((n) => row.fields[n].unclear)) return "UNCLEAR_FIELD";
  if ((["amount_paisa", "type", "date"] as const).some((n) => row.fields[n].confidence !== "high"))
    return "LOW_CONFIDENCE";
  return null;
}

/** Recompute every derived row field from the row's own state (as row_view.row_read_model does). */
export function refreshRow(row: PageRow, state: MockState): PageRow {
  const missing = missingFields(row);
  const cid = row.customer_link.customer_id;
  row.missing_fields = missing;
  row.complete = missing.length === 0;
  row.eligible_for_confirm_all = row.status === "proposed" && ineligibleReason(row) === null;
  row.customer_link.customer_name = cid === null ? null : (state.customers.find((c) => c.id === cid)?.name ?? null);
  row.match = row.status === "proposed" ? matchName(row.fields.customer.current, state) : null;
  const entry = row.entry_id === null ? undefined : state.entries.find((e) => e.id === row.entry_id);
  row.entry_status = entry === undefined ? null : entry.status;
  const f = row.fields;
  row.duplicate_of_entry_ids = !row.complete
    ? []
    : state.entries
        .filter(
          (e) =>
            e.status === "confirmed" &&
            !e.deleted &&
            e.id !== row.entry_id &&
            e.customer_id === cid &&
            e.amount_paisa === f.amount_paisa.current &&
            e.entry_type === f.type.current &&
            e.entry_date === f.date.current,
        )
        .sort((a, b) => cmp(a.created_at, b.created_at) || cmp(a.id, b.id))
        .map((e) => e.id);
  return row;
}

function refreshPage(state: MockState): void {
  const page = state.page;
  for (const row of page.rows) refreshRow(row, state);
  const counts = { proposed: 0, confirmed: 0, rejected: 0 };
  for (const row of page.rows) counts[row.status] += 1;
  page.row_counts = counts;
  if (page.status === "ready_for_review" || page.status === "reviewed")
    page.status = counts.proposed > 0 ? "ready_for_review" : "reviewed";
}

function pageView(state: MockState): PageWithRows {
  refreshPage(state);
  return copy(state.page);
}

function pageRead(state: MockState, id: string): Page | undefined {
  if (id === state.page.page_id) {
    const { rows: _rows, ...rest } = pageView(state);
    return rest;
  }
  return state.pages.find((p) => p.page_id === id);
}

function findRow(state: MockState, pageId: string, rowId: string): PageRow | MockResponse {
  if (pageRead(state, pageId) === undefined) return errorResponse("PAGE_NOT_FOUND");
  const row = pageId === state.page.page_id ? state.page.rows.find((r) => r.row_id === rowId) : undefined;
  return row ?? errorResponse("ROW_NOT_FOUND");
}

function requireProposed(row: PageRow): MockResponse | null {
  if (row.status === "confirmed") return errorResponse("ROW_ALREADY_CONFIRMED");
  if (row.status === "rejected") return errorResponse("ROW_ALREADY_REJECTED");
  return null;
}

function validatePatch(body: unknown): Partial<Record<FieldName, unknown>> | MockResponse {
  if (!isObject(body)) return errorResponse("VALIDATION_ERROR");
  const keys = Object.keys(body);
  if (keys.some((k) => !(FIELDS as readonly string[]).includes(k))) return errorResponse("VALIDATION_ERROR");
  if (keys.length === 0) return errorResponse("NO_FIELDS_TO_UPDATE");
  const out: Partial<Record<FieldName, unknown>> = {};
  if ("date" in body) {
    if (typeof body.date !== "string" || !isIsoDate(body.date.trim())) return errorResponse("INVALID_DATE_FORMAT");
    out.date = body.date.trim();
  }
  if ("customer" in body) {
    const v = body.customer;
    if (typeof v !== "string" || v.trim() === "" || v.length > 200) return errorResponse("VALIDATION_ERROR");
    out.customer = v.trim();
  }
  if ("item" in body) {
    const v = body.item;
    if (typeof v !== "string" || v.length > 500) return errorResponse("VALIDATION_ERROR");
    out.item = v;
  }
  if ("amount_paisa" in body) {
    const v = body.amount_paisa;
    if (typeof v !== "number") return errorResponse("INVALID_AMOUNT");
    if (!Number.isInteger(v)) return errorResponse("FLOAT_MONEY_VALUE");
    if (v < MIN_PAISA || v > MAX_PAISA) return errorResponse("INVALID_AMOUNT");
    out.amount_paisa = v;
  }
  if ("type" in body) {
    if (body.type !== "udhaar" && body.type !== "jama") return errorResponse("INVALID_ENTRY_TYPE");
    out.type = body.type;
  }
  return out;
}

function editRow(state: MockState, row: PageRow, body: unknown): MockResponse {
  const notProposed = requireProposed(row);
  if (notProposed) return notProposed;
  const values = validatePatch(body);
  if (isResponse(values)) return values;
  for (const name of FIELDS) {
    if (!(name in values)) continue;
    const field = row.fields[name] as { current: unknown; confidence: string; unclear: boolean; edited: boolean };
    if (field.current === values[name]) continue;
    field.current = values[name];
    field.confidence = "high";
    field.unclear = false;
    field.edited = true;
    if (name === "customer") {
      const m = matchName(values.customer as string, state);
      const exact = m.status === "exact" ? m.candidates[0] : undefined;
      row.customer_link = exact
        ? { customer_id: exact.customer_id, customer_name: exact.customer_name, link_status: "auto_exact" }
        : { customer_id: null, customer_name: null, link_status: "unresolved" };
    }
  }
  refreshPage(state);
  return ok({ ...copy(row), notices: [] });
}

/** Confirm one proposed row: create a confirmed Entry. Returns an error response or null. */
function confirmRow(state: MockState, row: PageRow): MockResponse | null {
  const notProposed = requireProposed(row);
  if (notProposed) return notProposed;
  const missing = missingFields(row);
  if (missing.length > 0) return rowIncomplete(missing);
  refreshRow(row, state);
  if (row.duplicate_of_entry_ids.length > 0) {
    return errorResponse("DUPLICATE_ENTRY", { message: `Duplicate of confirmed entry ${row.duplicate_of_entry_ids[0]}` });
  }
  const f = row.fields;
  const entry: Entry = {
    id: nextId(state, "entry"),
    customer_id: row.customer_link.customer_id as string,
    amount_paisa: f.amount_paisa.current as number,
    entry_type: f.type.current as "udhaar" | "jama",
    entry_date: f.date.current as string,
    source: `page:${row.page_id}:row${row.line_number}`,
    status: "confirmed",
    notes: f.item.current,
    deleted: false,
    created_at: state.now,
    confidence_amount: f.amount_paisa.confidence,
    confidence_type: f.type.confidence,
    confidence_date: f.date.confidence,
  };
  state.entries.push(entry);
  state.auditRecords.push({
    id: nextId(state, "audit"),
    action_type: "entry.confirm",
    record_id: entry.id,
    record_type: "entry",
    actor: "shopkeeper",
    timestamp: state.now,
    snapshot_before: JSON.stringify({ amount_paisa: entry.amount_paisa, entry_type: entry.entry_type, status: "proposed" }),
    snapshot_after: JSON.stringify({ amount_paisa: entry.amount_paisa, entry_type: entry.entry_type, status: "confirmed" }),
  });
  row.status = "confirmed";
  row.entry_id = entry.id;
  refreshPage(state);
  return null;
}

function customerAction(state: MockState, row: PageRow, body: unknown): MockResponse {
  if (!isObject(body) || (body.action !== "link" && body.action !== "create_new"))
    return errorResponse("VALIDATION_ERROR");
  const saveAlias = body.save_alias === undefined ? false : body.save_alias;
  if (typeof saveAlias !== "boolean") return errorResponse("VALIDATION_ERROR");
  const notProposed = requireProposed(row);
  if (notProposed) return notProposed;
  let customer: Customer;
  let created = false;
  if (body.action === "link") {
    if (typeof body.customer_id !== "string") return errorResponse("MISSING_REQUIRED_FIELD");
    const found = activeCustomer(state, body.customer_id);
    if (!found) return errorResponse("CUSTOMER_NOT_FOUND");
    customer = found;
  } else {
    const raw = body.name ?? row.fields.customer.current;
    if (typeof raw !== "string" || raw.trim() === "") return errorResponse("VALIDATION_ERROR");
    customer = { id: nextId(state, "cust"), name: raw.trim(), created_at: state.now, deleted: false };
    state.customers.push(customer);
    created = true;
  }
  row.customer_link = { customer_id: customer.id, customer_name: customer.name, link_status: "shopkeeper" };
  const written = row.fields.customer.current;
  const aliasSaved = saveAlias && written !== null && written.trim() !== "" && nameKey(written) !== nameKey(customer.name);
  refreshPage(state);
  return ok(
    { row: copy(row), customer_id: customer.id, customer_created: created, alias_saved: aliasSaved },
    created ? 201 : 200,
  );
}

function confirmAll(state: MockState, body: unknown): MockResponse {
  const ack = isObject(body) && body.acknowledge_total_mismatch === true;
  if (state.page.arithmetic?.mismatch === true && !ack) return errorResponse("TOTAL_MISMATCH_UNACKNOWLEDGED");
  const confirmed: string[] = [];
  const skipped: { row_id: string; reason: string }[] = [];
  const proposed = state.page.rows
    .filter((r) => r.status === "proposed")
    .sort((a, b) => a.line_number - b.line_number);
  for (const row of proposed) {
    const reason = ineligibleReason(row);
    if (reason !== null) {
      skipped.push({ row_id: row.row_id, reason });
      continue;
    }
    const failure = confirmRow(state, row);
    if (failure) skipped.push({ row_id: row.row_id, reason: (failure.json as ErrorBody).error_code });
    else confirmed.push(row.row_id);
  }
  return ok({ confirmed, skipped, confirmed_count: confirmed.length, skipped_count: skipped.length });
}

function uploadPage(state: MockState, req: MockRequest): MockResponse {
  const file = formValues(req, "file")[0];
  if (!isFile(file)) return errorResponse("MISSING_REQUIRED_FIELD");
  const year = formText(req, "year");
  if (year !== undefined && !(/^[0-9]{4}$/.test(year.trim()) && +year >= 1900 && +year <= 2100))
    return errorResponse("INVALID_YEAR");
  const number = formText(req, "page_number");
  if (number !== undefined && !(/^[0-9]+$/.test(number.trim()) && +number >= 1))
    return errorResponse("INVALID_PAGE_NUMBER");
  if (file.size > MAX_IMAGE_BYTES) return errorResponse("IMAGE_TOO_LARGE");
  if (file.size === 0) return errorResponse("IMAGE_EMPTY");
  if (!IMAGE_TYPES.has(file.contentType)) return errorResponse("IMAGE_UNSUPPORTED_FORMAT");
  return ok(pageView(state), 201);
}

// ------------------------------------------------------------------ balances, summary, candidates

const confirmedEntries = (state: MockState, customerId: string) =>
  state.entries.filter((e) => e.customer_id === customerId && e.status === "confirmed" && !e.deleted);

/** FIFO over confirmed entries (backend/app/services/balance.py), integer paisa only. */
function fifo(state: MockState, customer: Customer): { record: Balance; oldest: Entry | null } {
  const entries = confirmedEntries(state, customer.id);
  const udhaars = entries
    .filter((e) => e.entry_type === "udhaar")
    .sort(
      (a, b) =>
        cmp(a.entry_date, b.entry_date) ||
        b.amount_paisa - a.amount_paisa ||
        Number(a.notes === null) - Number(b.notes === null) ||
        cmp(a.notes ?? "", b.notes ?? "") ||
        cmp(a.source, b.source),
    );
  const totalUdhaar = udhaars.reduce((s, e) => s + e.amount_paisa, 0);
  const totalJama = entries.filter((e) => e.entry_type === "jama").reduce((s, e) => s + e.amount_paisa, 0);
  const balance = totalUdhaar - totalJama;
  let oldest: Entry | null = null;
  if (balance > 0) {
    let remaining = totalJama;
    for (const u of udhaars) {
      if (remaining >= u.amount_paisa) remaining -= u.amount_paisa;
      else {
        oldest = u;
        break;
      }
    }
  }
  const oldestDate = oldest?.entry_date ?? null;
  return {
    record: {
      customer_id: customer.id,
      customer_name: customer.name,
      balance_paisa: balance,
      is_advance: balance < 0,
      days_overdue: oldestDate === null ? 0 : Math.max(0, daysBetween(oldestDate, state.today)),
      oldest_unpaid_date: oldestDate,
    },
    oldest,
  };
}

const byOverdue = (a: Balance, b: Balance) =>
  b.days_overdue - a.days_overdue || cmp(a.customer_name, b.customer_name) || cmp(a.customer_id, b.customer_id);

function balances(state: MockState): Balance[] {
  return state.customers
    .filter((c) => !c.deleted)
    .map((c) => fifo(state, c).record)
    .sort(byOverdue);
}

function summary(state: MockState, query: Record<string, string>): MockResponse {
  const { year, month, customer_id: customerId } = query;
  const digits = /^[0-9]{1,4}$/;
  if (year === undefined || month === undefined || !digits.test(year) || !digits.test(month))
    return errorResponse("INVALID_MONTH_FORMAT");
  const y = Number(year);
  const m = Number(month);
  if (y < 1 || y > 9999 || m < 1 || m > 12)
    return errorResponse("INVALID_MONTH_FORMAT", { message: "year must be 1-9999 and month must be 1-12" });
  if (customerId !== undefined && !activeCustomer(state, customerId)) return errorResponse("CUSTOMER_NOT_FOUND_LEDGER");
  const pad = (n: number, w: number) => String(n).padStart(w, "0");
  const start = `${pad(y, 4)}-${pad(m, 2)}-01`;
  const next = m === 12 ? `${pad(y + 1, 4)}-01-01` : `${pad(y, 4)}-${pad(m + 1, 2)}-01`;
  const rows = state.entries.filter(
    (e) => e.status === "confirmed" && !e.deleted && (customerId === undefined || e.customer_id === customerId),
  );
  const sum = (type: string, from: string) =>
    rows.filter((e) => e.entry_type === type && e.entry_date >= from && e.entry_date < next).reduce((s, e) => s + e.amount_paisa, 0);
  const udhaar = sum("udhaar", start);
  const jama = sum("jama", start);
  return ok({
    year: y,
    month: m,
    customer_id: customerId ?? null,
    udhaar_total_paisa: udhaar,
    jama_total_paisa: jama,
    net_change_paisa: udhaar - jama,
    total_outstanding_paisa: sum("udhaar", "") - sum("jama", ""),
  });
}

function candidates(state: MockState): Candidate[] {
  const out: Candidate[] = [];
  const views = state.customers
    .filter((c) => !c.deleted)
    .map((c) => ({ c, ...fifo(state, c) }))
    .filter((v) => v.record.balance_paisa > 0 && !state.settings[v.c.id]?.do_not_remind)
    .sort((a, b) => byOverdue(a.record, b.record));
  for (const v of views) {
    const approved = state.reminders
      .filter((r) => r.customer_id === v.c.id && r.status === "approved" && r.approved_at !== null)
      .map((r) => r.approved_at as string)
      .sort(cmp);
    out.push({
      customer_id: v.c.id,
      customer_name: v.c.name,
      balance_paisa: v.record.balance_paisa,
      oldest_unpaid_date: v.record.oldest_unpaid_date ?? "",
      days_overdue: v.record.days_overdue,
      has_phone: Boolean(state.settings[v.c.id]?.phone),
      do_not_remind: false,
      proof_available: v.oldest !== null && v.oldest.source.startsWith("page:"),
      last_approved_at: approved.length > 0 ? approved[approved.length - 1] : null,
      open_draft_id: state.reminders.find((r) => r.customer_id === v.c.id && r.status === "draft")?.reminder_id ?? null,
    });
  }
  return out;
}

function settingsView(state: MockState, customerId: string): ReminderSettings {
  return (
    state.settings[customerId] ?? { customer_id: customerId, do_not_remind: false, phone: null, has_phone: false }
  );
}

function putSettings(state: MockState, customerId: string, body: unknown): MockResponse {
  if (!activeCustomer(state, customerId)) return errorResponse("CUSTOMER_NOT_FOUND");
  if (!isObject(body)) return errorResponse("INVALID_REQUEST");
  const next = { ...settingsView(state, customerId) };
  if ("do_not_remind" in body) {
    if (typeof body.do_not_remind !== "boolean") return errorResponse("INVALID_REQUEST");
    next.do_not_remind = body.do_not_remind;
  }
  if ("phone" in body) {
    const raw = body.phone;
    if (raw === null || raw === "") next.phone = null;
    else if (typeof raw !== "string") return errorResponse("INVALID_PHONE");
    else {
      let digits = raw.replace(/[\s\-()]/g, "").replace(/^\+/, "");
      if (/^0[0-9]{10}$/.test(digits)) digits = "92" + digits.slice(1);
      if (!/^[0-9]{10,15}$/.test(digits)) return errorResponse("INVALID_PHONE");
      next.phone = digits;
    }
  }
  next.has_phone = next.phone !== null;
  state.settings[customerId] = next;
  return ok(copy(next));
}

// ------------------------------------------------------------------ reminders

function syncShare(r: Reminder): Reminder {
  const approved = r.status === "approved";
  r.share = {
    share_link: approved ? r.share_link : null,
    share_text: approved ? r.message_text : null,
    proof_url: r.proof_filename !== null ? `/reminders/${r.reminder_id}/proof` : null,
    proof_filename: r.proof_filename,
    proof_content_type: r.proof_filename !== null ? "image/png" : null,
  };
  r.proof_url = r.share.proof_url;
  r.direction = r.language === "urdu" ? "rtl" : "ltr";
  return r;
}

function draftReminder(state: MockState, body: unknown): MockResponse {
  if (!isObject(body) || typeof body.customer_id !== "string") return errorResponse("INVALID_REQUEST");
  const shop = body.shop_name ?? null;
  if (shop !== null && (typeof shop !== "string" || shop.trim() === "")) return errorResponse("INVALID_REQUEST");
  const includeProof = body.include_proof_note ?? true;
  if (typeof includeProof !== "boolean") return errorResponse("INVALID_REQUEST");
  if (body.language !== "urdu" && body.language !== "roman_urdu") return errorResponse("INVALID_LANGUAGE");
  const customer = activeCustomer(state, body.customer_id);
  if (!customer) return errorResponse("CUSTOMER_NOT_FOUND");
  if (state.settings[customer.id]?.do_not_remind) return errorResponse("CUSTOMER_DO_NOT_REMIND");
  const { record, oldest } = fifo(state, customer);
  if (record.balance_paisa <= 0 || record.oldest_unpaid_date === null) return errorResponse("NO_BALANCE_DUE");
  const open = state.reminders.find((r) => r.customer_id === customer.id && r.status === "draft");
  if (open) return errorResponse("DRAFT_ALREADY_OPEN", { reminder_id: open.reminder_id });
  const hasProof = oldest !== null && oldest.source.startsWith("page:");
  const reminder: Reminder = syncShare({
    reminder_id: nextId(state, "rem"),
    customer_id: customer.id,
    customer_name: customer.name,
    status: "draft",
    language: body.language,
    direction: "ltr",
    shop_name: shop,
    include_proof_note: includeProof,
    message_text: buildReminderMessage(body.language, {
      customerName: customer.name,
      amountPaisa: record.balance_paisa,
      oldestUnpaidDate: record.oldest_unpaid_date,
      shopName: shop,
      includeProofSentence: includeProof && hasProof,
    }),
    balance_paisa: record.balance_paisa,
    oldest_unpaid_date: record.oldest_unpaid_date,
    days_overdue: record.days_overdue,
    proof_available: hasProof,
    proof_url: null,
    proof_filename: hasProof ? proofFilename(customer.name, customer.id) : null,
    share_link: null,
    share: { share_link: null, share_text: null, proof_url: null, proof_filename: null, proof_content_type: null },
    approved_at: null,
    delivery: null,
    created_at: state.now,
  });
  state.reminders.push(reminder);
  return ok(copy(reminder), 201);
}

function findDraft(state: MockState, id: string): Reminder | MockResponse {
  const r = state.reminders.find((x) => x.reminder_id === id);
  if (!r) return errorResponse("REMINDER_NOT_FOUND");
  if (r.status !== "draft") return errorResponse("REMINDER_NOT_DRAFT");
  return r;
}

function editReminder(state: MockState, id: string, body: unknown): MockResponse {
  const r = findDraft(state, id);
  if (isResponse(r)) return r;
  const text = isObject(body) ? body.message_text : undefined;
  if (typeof text !== "string" || text.trim() === "" || [...text].length > 1000)
    return errorResponse("MESSAGE_TEXT_INVALID");
  r.message_text = text;
  return ok(copy(syncShare(r)));
}

function approveReminder(state: MockState, id: string): MockResponse {
  const r = findDraft(state, id);
  if (isResponse(r)) return r;
  const customer = activeCustomer(state, r.customer_id);
  if (!customer) return errorResponse("CUSTOMER_NOT_FOUND");
  const settings = state.settings[customer.id];
  if (settings?.do_not_remind) return errorResponse("CUSTOMER_DO_NOT_REMIND");
  const { record } = fifo(state, customer);
  if (
    record.oldest_unpaid_date === null ||
    record.balance_paisa !== r.balance_paisa ||
    record.oldest_unpaid_date !== r.oldest_unpaid_date
  )
    return errorResponse("REMINDER_STALE", { balance_paisa: record.balance_paisa });
  r.status = "approved";
  r.approved_at = state.now;
  r.delivery = "manual_share";
  r.share_link = shareLink(r.message_text, settings?.phone ?? null);
  return ok(copy(syncShare(r)));
}

function listReminders(state: MockState, query: Record<string, string>): MockResponse {
  const p = paging(query);
  if (isResponse(p)) return p;
  const status = query.status?.trim() || undefined;
  if (status !== undefined && !["draft", "approved", "discarded"].includes(status)) return errorResponse("INVALID_STATUS");
  const items = state.reminders
    .filter((r) => (status === undefined || r.status === status) && (!query.customer_id || r.customer_id === query.customer_id))
    .sort((a, b) => cmp(b.created_at, a.created_at) || cmp(b.reminder_id, a.reminder_id));
  return ok(paginate(copy(items), p));
}

function proof(state: MockState, id: string, query: Record<string, string>): MockResponse {
  const r = state.reminders.find((x) => x.reminder_id === id);
  if (!r) return errorResponse("REMINDER_NOT_FOUND");
  if (r.proof_filename === null) return errorResponse("PROOF_NOT_AVAILABLE");
  const download = ["true", "1", "yes", "on"].includes((query.download ?? "").toLowerCase());
  const name = r.proof_filename;
  const disposition = download
    ? `attachment; filename="${name}"; filename*=UTF-8''${encodeURIComponent(name)}`
    : `inline; filename="${name}"`;
  return {
    status: 200,
    bytes: pngBytes("proof"),
    contentType: "image/png",
    headers: { ...IMAGE_HEADERS, "Content-Disposition": disposition },
  };
}

// ------------------------------------------------------------------ queries

function parseIntent(text: string): { kind: QueryAnswer["intent"]["kind"]; customer_name: string | null } {
  const t = text.trim();
  if (/\b(kul|total)\b|کل /i.test(t)) return { kind: "total_outstanding", customer_name: null };
  if (/purana|purane|oldest|پرانا|پرانے/i.test(t)) return { kind: "top_overdue", customer_name: null };
  const m =
    /^(.+?)\s+(?:ka|ki|ke|کا|کی|کے)\s+(?:kitna|kitni|کتنا|کتنی)/i.exec(t) ?? /how much does (.+?) owe/i.exec(t);
  if (m) return { kind: "customer_balance", customer_name: m[1].trim() };
  return { kind: "unknown", customer_name: null };
}

function query(state: MockState, req: MockRequest): MockResponse {
  if (req.bodyKind !== "json" || !(req.contentType ?? "").toLowerCase().startsWith("application/json"))
    return errorResponse("UNSUPPORTED_MEDIA_TYPE");
  const body = req.body;
  const text = isObject(body) ? body.text : undefined;
  if (typeof text !== "string" || text.trim() === "" || [...text.trim()].length > 500)
    return errorResponse("QUERY_TEXT_INVALID");
  const rawLang = isObject(body) ? body.answer_language : undefined;
  if (rawLang !== undefined && rawLang !== "urdu" && rawLang !== "roman_urdu" && rawLang !== "english")
    return errorResponse("INVALID_LANGUAGE");
  const lang: AnswerLang = rawLang ?? (/[\u0600-\u06FF]/.test(text) ? "urdu" : "roman_urdu");
  const customerId = isObject(body) ? body.customer_id : undefined;
  if (customerId !== undefined && customerId !== null && typeof customerId !== "string")
    return errorResponse("INVALID_REQUEST");
  const intent = parseIntent(text);

  let render: AnswerText = answerTexts.notUnderstood;
  let matchStatus: QueryAnswer["match_status"] = null;
  let cands: QueryAnswer["candidates"] = [];
  let record: Balance | null = null;
  let total: number | null = null;
  let count: number | null = null;
  let items: QueryAnswer["items"] = [];

  if (intent.kind === "customer_balance") {
    if (typeof customerId === "string") {
      const c = activeCustomer(state, customerId);
      if (!c) return errorResponse("CUSTOMER_NOT_FOUND");
      record = fifo(state, c).record;
      matchStatus = "exact";
    } else {
      const m = matchName(intent.customer_name, state);
      matchStatus = m.status;
      if (m.status === "exact" && m.candidates.length > 0) {
        cands = m.candidates;
        record = fifo(state, activeCustomer(state, m.candidates[0].customer_id) as Customer).record;
      } else if (m.status === "none") {
        render = answerTexts.noCustomer;
      } else {
        cands = m.candidates;
        render = answerTexts.chooseCustomer;
      }
    }
    if (record) render = answerTexts.balance(record);
  } else if (intent.kind === "total_outstanding") {
    const positive = balances(state).filter((b) => b.balance_paisa > 0);
    total = positive.reduce((s, b) => s + b.balance_paisa, 0);
    count = positive.length;
    render = answerTexts.total(total, count);
  } else if (intent.kind === "top_overdue") {
    const top = balances(state)
      .filter((b) => b.balance_paisa > 0)
      .sort(
        (a, b) =>
          b.days_overdue - a.days_overdue ||
          b.balance_paisa - a.balance_paisa ||
          cmp(a.customer_name, b.customer_name) ||
          cmp(a.customer_id, b.customer_id),
      )
      .slice(0, 5);
    items = top.map((b) => ({
      customer_id: b.customer_id,
      customer_name: b.customer_name,
      balance_paisa: b.balance_paisa,
      days_overdue: b.days_overdue,
      oldest_unpaid_date: b.oldest_unpaid_date ?? "",
    }));
    render = answerTexts.oldest(top);
  }

  const answer: QueryAnswer = {
    intent,
    parser_used: "fallback",
    match_status: matchStatus,
    answer_language: lang,
    direction: lang === "urdu" ? "rtl" : "ltr",
    answer_text: render(lang),
    message_ur: lang === "urdu" ? null : render("urdu"),
    candidates: cands,
    customer_id: record?.customer_id ?? null,
    customer_name: record?.customer_name ?? null,
    balance_paisa: record?.balance_paisa ?? null,
    is_advance: record?.is_advance ?? null,
    days_overdue: record?.days_overdue ?? null,
    oldest_unpaid_date: record?.oldest_unpaid_date ?? null,
    total_outstanding_paisa: total,
    customer_count: count,
    items,
  };
  return ok(answer);
}

// ------------------------------------------------------------------ imports

function importView(state: MockState): Import {
  const rec = state.importRecord;
  const counts: Record<string, number> = { queued: 0, reading: 0, pending_read: 0, ready_for_review: 0, reviewed: 0 };
  for (const p of rec.pages) counts[p.status] += 1;
  rec.counts = counts;
  rec.status =
    counts.queued > 0 || counts.reading > 0
      ? "processing"
      : counts.pending_read > 0 || rec.rejected_files.length > 0
        ? "completed_with_errors"
        : "completed";
  return copy(rec);
}

function createImport(state: MockState, req: MockRequest): MockResponse {
  const year = formText(req, "year");
  if (year !== undefined && !(/^[0-9]{4}$/.test(year.trim()) && +year >= 1900 && +year <= 2100))
    return errorResponse("INVALID_YEAR");
  const files = formValues(req, "files").filter(isFile);
  if (files.length === 0) return errorResponse("MISSING_REQUIRED_FIELD");
  if (files.length > MAX_IMPORT_FILES) return errorResponse("TOO_MANY_PAGES");
  if (files.reduce((s, f) => s + f.size, 0) > MAX_IMPORT_BYTES) return errorResponse("IMPORT_TOO_LARGE");
  return ok(importView(state), 202);
}

/** Resume requeues pending pages (202); the next GET finishes them (simulated progress). */
function resumeImport(state: MockState): MockResponse {
  const pending = state.importRecord.pages.filter((p) => p.status === "pending_read");
  if (pending.length === 0) return ok(importView(state), 200);
  for (const p of pending) {
    p.status = "queued";
    p.last_error_code = null;
  }
  return ok(importView(state), 202);
}

function getImport(state: MockState): MockResponse {
  const view = ok(importView(state));
  for (const p of state.importRecord.pages) if (p.status === "queued") p.status = "ready_for_review";
  return view;
}

function regenerateReports(state: MockState, query: Record<string, string>): MockResponse {
  const raw = query.reference_date?.trim() || undefined;
  if (raw !== undefined && !isIsoDate(raw)) return errorResponse("INVALID_DATE_FORMAT");
  state.auditReport = { ...state.auditReport, revision: state.auditReport.revision + 1, generated_at: state.now, reference_date: raw ?? null };
  return ok({ import_id: state.importRecord.import_id, reference_date: raw ?? null, reports: [copy(state.auditReport)] });
}

// ------------------------------------------------------------------ routing

type Ctx = { req: MockRequest; state: MockState; p: string[] };
type Route = [method: string, pattern: RegExp, run: (ctx: Ctx) => MockResponse];

const SEG = "([^/]+)";
const r = (path: string) => new RegExp(`^${path.replaceAll(":id", SEG)}$`);

function withRow(ctx: Ctx, run: (row: PageRow) => MockResponse): MockResponse {
  const row = findRow(ctx.state, ctx.p[0], ctx.p[1]);
  return isResponse(row) ? row : run(row);
}

function rowResult(ctx: Ctx, action: (row: PageRow) => MockResponse | null): MockResponse {
  return withRow(ctx, (row) => action(row) ?? ok(copy(row)));
}

const ROUTES: Route[] = [
  // pages
  ["POST", r("/pages"), ({ req, state }) => uploadPage(state, req)],
  ["GET", r("/pages"), ({ req, state }) => {
    const p = paging(req.query);
    if (isResponse(p)) return p;
    const status = req.query.status?.trim() || undefined;
    if (status !== undefined && !["queued", "reading", "pending_read", "ready_for_review", "reviewed"].includes(status))
      return errorResponse("VALIDATION_ERROR");
    const items = state.pages
      .map((pg) => (pg.page_id === state.page.page_id ? (pageRead(state, pg.page_id) as Page) : copy(pg)))
      .filter((pg) => status === undefined || pg.status === status);
    return ok(paginate(items, p));
  }],
  ["GET", r("/pages/:id"), ({ state, p }) => {
    const page = pageRead(state, p[0]);
    return page ? ok(page) : errorResponse("PAGE_NOT_FOUND");
  }],
  ["POST", r("/pages/:id/read"), ({ state, p }) => {
    if (pageRead(state, p[0]) === undefined) return errorResponse("PAGE_NOT_FOUND");
    if (p[0] !== state.page.page_id) return errorResponse("PAGE_ALREADY_READ", { page_id: p[0] });
    return ok(pageView(state));
  }],
  ["GET", r("/pages/:id/image"), ({ state, p }) =>
    pageRead(state, p[0]) === undefined
      ? errorResponse("PAGE_NOT_FOUND")
      : { status: 200, bytes: pngBytes("page_image"), contentType: "image/png", headers: { ...IMAGE_HEADERS } }],
  ["GET", r("/pages/:id/audit-report"), ({ state, p }) => {
    if (pageRead(state, p[0]) === undefined) return errorResponse("PAGE_NOT_FOUND");
    return p[0] === state.auditReport.page_id ? ok(copy(state.auditReport)) : errorResponse("REPORT_NOT_AVAILABLE", { page_id: p[0] });
  }],
  ["GET", r("/pages/:id/rows"), ({ req, state, p }) => {
    if (pageRead(state, p[0]) === undefined) return errorResponse("PAGE_NOT_FOUND");
    const pg = paging(req.query);
    if (isResponse(pg)) return pg;
    const status = req.query.status?.trim() || undefined;
    if (status !== undefined && !["proposed", "confirmed", "rejected"].includes(status))
      return errorResponse("VALIDATION_ERROR");
    const rows = p[0] === state.page.page_id ? pageView(state).rows : [];
    return ok(paginate(rows.filter((row) => status === undefined || row.status === status), pg));
  }],
  ["GET", r("/pages/:id/rows/:id"), (ctx) => withRow(ctx, (row) => (refreshPage(ctx.state), ok(copy(row))))],
  ["PATCH", r("/pages/:id/rows/:id"), (ctx) => withRow(ctx, (row) => editRow(ctx.state, row, ctx.req.body))],
  ["POST", r("/pages/:id/rows/:id/confirm"), (ctx) => rowResult(ctx, (row) => confirmRow(ctx.state, row))],
  ["POST", r("/pages/:id/rows/:id/reject"), (ctx) => rowResult(ctx, (row) => {
    const bad = requireProposed(row);
    if (bad) return bad;
    row.status = "rejected";
    refreshPage(ctx.state);
    return null;
  })],
  ["POST", r("/pages/:id/rows/:id/restore"), (ctx) => rowResult(ctx, (row) => {
    if (row.status !== "rejected") return errorResponse("ROW_NOT_REJECTED");
    row.status = "proposed";
    refreshPage(ctx.state);
    return null;
  })],
  ["GET", r("/pages/:id/rows/:id/customer-matches"), (ctx) =>
    withRow(ctx, (row) => ok(matchName(row.fields.customer.current, ctx.state)))],
  ["POST", r("/pages/:id/rows/:id/customer"), (ctx) => withRow(ctx, (row) => customerAction(ctx.state, row, ctx.req.body))],
  ["GET", r("/pages/:id/rows/:id/crop"), (ctx) =>
    withRow(ctx, () => ({ status: 200, bytes: pngBytes("crop"), contentType: "image/png", headers: { ...IMAGE_HEADERS } }))],
  ["POST", r("/pages/:id/confirm-all"), ({ req, state, p }) =>
    p[0] === state.page.page_id ? confirmAll(state, req.body) : errorResponse("PAGE_NOT_FOUND")],
  ["GET", r("/customer-matches"), ({ req, state }) =>
    req.query.name === undefined ? errorResponse("MISSING_REQUIRED_FIELD") : ok(matchName(req.query.name, state))],

  // imports
  ["POST", r("/imports"), ({ req, state }) => createImport(state, req)],
  ["GET", r("/imports/:id"), ({ state, p }) =>
    p[0] === state.importRecord.import_id ? getImport(state) : errorResponse("IMPORT_NOT_FOUND")],
  ["POST", r("/imports/:id/resume"), ({ state, p }) =>
    p[0] === state.importRecord.import_id ? resumeImport(state) : errorResponse("IMPORT_NOT_FOUND")],
  ["POST", r("/imports/:id/audit-reports"), ({ req, state, p }) =>
    p[0] === state.importRecord.import_id ? regenerateReports(state, req.query) : errorResponse("IMPORT_NOT_FOUND")],

  // customers (bare arrays, F1)
  ["GET", r("/customers"), ({ state }) => ok(copy(state.customers.filter((c) => !c.deleted)))],
  ["POST", r("/customers"), ({ req, state }) => {
    const name = isObject(req.body) ? req.body.name : undefined;
    if (name === undefined) return { status: 422, json: { error_code: "MISSING_REQUIRED_FIELD", message: "Required field 'name' is missing" } };
    if (typeof name !== "string" || name.trim() === "") return ledgerValidation("name");
    const c: Customer = { id: nextId(state, "cust"), name, created_at: state.now, deleted: false };
    state.customers.push(c);
    return ok(copy(c), 201);
  }],
  ["GET", r("/customers/:id"), ({ state, p }) => {
    const c = activeCustomer(state, p[0]);
    return c ? ok(copy(c)) : errorResponse("CUSTOMER_NOT_FOUND_LEDGER");
  }],
  ["PATCH", r("/customers/:id"), ({ req, state, p }) => {
    const c = activeCustomer(state, p[0]);
    if (!c) return errorResponse("CUSTOMER_NOT_FOUND_LEDGER");
    const name = isObject(req.body) ? req.body.name : undefined;
    if (name === undefined) return { status: 422, json: { error_code: "MISSING_REQUIRED_FIELD", message: "Required field 'name' is missing" } };
    if (typeof name !== "string" || name.trim() === "") return ledgerValidation("name");
    c.name = name;
    return ok(copy(c));
  }],
  ["GET", r("/customers/:id/audit"), ({ state, p }) => {
    if (!activeCustomer(state, p[0])) return errorResponse("CUSTOMER_NOT_FOUND_LEDGER");
    const entryIds = new Set(state.entries.filter((e) => e.customer_id === p[0]).map((e) => e.id));
    return ok(copy(state.auditRecords.filter((a) => a.record_id === p[0] || entryIds.has(a.record_id))));
  }],
  ["GET", r("/customers/:id/reminder-settings"), ({ state, p }) =>
    activeCustomer(state, p[0]) ? ok(copy(settingsView(state, p[0]))) : errorResponse("CUSTOMER_NOT_FOUND")],
  ["PUT", r("/customers/:id/reminder-settings"), ({ req, state, p }) => putSettings(state, p[0], req.body)],

  // entries (bare array, F1)
  ["GET", r("/entries"), ({ req, state }) => {
    const { customer_id: cid, status } = req.query;
    if (status !== undefined && status !== "proposed" && status !== "confirmed") return ledgerValidation("status");
    const items = state.entries
      .filter((e) => !e.deleted && (cid === undefined || e.customer_id === cid) && (status === undefined || e.status === status))
      .sort((a, b) => cmp(a.entry_date, b.entry_date) || cmp(a.created_at, b.created_at) || cmp(a.id, b.id));
    return ok(copy(items));
  }],
  ["GET", r("/entries/:id"), ({ state, p }) => {
    const e = state.entries.find((x) => x.id === p[0] && !x.deleted);
    return e ? ok(copy(e)) : errorResponse("ENTRY_NOT_FOUND");
  }],
  ["GET", r("/entries/:id/audit"), ({ state, p }) =>
    state.entries.some((x) => x.id === p[0])
      ? ok(copy(state.auditRecords.filter((a) => a.record_id === p[0])))
      : errorResponse("ENTRY_NOT_FOUND")],

  // balances (bare array, F1) and summary
  ["GET", r("/balances"), ({ state }) => ok(balances(state))],
  ["GET", r("/balances/:id"), ({ state, p }) => {
    const c = activeCustomer(state, p[0]);
    return c ? ok(fifo(state, c).record) : errorResponse("CUSTOMER_NOT_FOUND_LEDGER");
  }],
  ["GET", r("/summary"), ({ req, state }) => summary(state, req.query)],

  // reminders
  ["GET", r("/reminders/candidates"), ({ req, state }) => {
    const p = paging(req.query);
    return isResponse(p) ? p : ok(paginate(candidates(state), p));
  }],
  ["POST", r("/reminders/drafts"), ({ req, state }) => draftReminder(state, req.body)],
  ["GET", r("/reminders"), ({ req, state }) => listReminders(state, req.query)],
  ["GET", r("/reminders/:id"), ({ state, p }) => {
    const rem = state.reminders.find((x) => x.reminder_id === p[0]);
    return rem ? ok(copy(rem)) : errorResponse("REMINDER_NOT_FOUND");
  }],
  ["PATCH", r("/reminders/:id"), ({ req, state, p }) => editReminder(state, p[0], req.body)],
  ["POST", r("/reminders/:id/discard"), ({ state, p }) => {
    const rem = findDraft(state, p[0]);
    if (isResponse(rem)) return rem;
    rem.status = "discarded";
    return ok(copy(syncShare(rem)));
  }],
  ["POST", r("/reminders/:id/approve"), ({ state, p }) => approveReminder(state, p[0])],
  ["GET", r("/reminders/:id/proof"), ({ req, state, p }) => proof(state, p[0], req.query)],

  // queries
  ["POST", r("/queries"), ({ req, state }) => query(state, req)],
];

/**
 * Answer one request. Returns `undefined` when no Backend route has this
 * method and path, so the caller can fail loudly (Requirement 18.3).
 */
export function handle(req: MockRequest, state: MockState): MockResponse | undefined {
  state.log.push(req);
  const method = req.method.toUpperCase();
  const queued = state.queued.findIndex((q) => q.method.toUpperCase() === method && q.path === req.path);
  if (queued >= 0) return state.queued.splice(queued, 1)[0].response;
  for (const [m, pattern, run] of ROUTES) {
    if (m !== method) continue;
    const match = pattern.exec(req.path);
    if (match) return run({ req, state, p: match.slice(1).map(decodeURIComponent) });
  }
  return undefined;
}
