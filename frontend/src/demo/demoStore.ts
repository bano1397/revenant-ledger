/**
 * Demo_Store (Requirements 20.9, 20.10, 20.20).
 *
 * An in-memory reducer over the recorded Demo_Fixture. Every change made in
 * Demo Mode lives here and nowhere else: no web storage, no cache, no
 * network. `reset` (and a new store) gives a deep copy of the recorded state.
 *
 * The rules mirror the Backend services so the demo behaves like the real app:
 * - rows: `backend/app/services/row_rules.py`, `row_service.py`, `row_view.py`
 * - entries: `entry_service.py` (photo-sourced duplicate check)
 * - customers and matching: `customer_service.py`, `name_matcher.py`
 * - balances: `balance.py` (see `demoFifo.ts`), summary: `routers/summary.py`
 * - reminders: `reminders/reminder_service.py`, `validation.py`,
 *   `candidate_service.py`, `share.py`
 *
 * Balances, summary, candidates and every derived row field (missing fields,
 * eligibility, match, duplicates, entry status, row counts) are recomputed
 * from the stored rows and entries on every read; nothing derived is stored.
 *
 * Approximations (the fixture alone cannot represent them):
 * - New ids are `demo-<kind>-<n>`. Timestamps of new records reuse recorded
 *   Backend times: `reminder_draft.created_at` for created records and
 *   `reminder_approved.approved_at` for approvals. A draft that matches the
 *   recorded draft exactly reuses its recorded id and `created_at`.
 * - Date edits are accepted only as `YYYY-MM-DD`; the Backend also parses
 *   handwritten forms (`parse_date_text`), which the demo does not port.
 * - Proof availability: a `page:<id>:row<n>` source resolves when it names a
 *   row of the sample page, or when it is the source of a recorded fixture
 *   entry (the recorded candidates show the Backend had those proofs).
 * - The recorded customers carry no aliases; matching uses their names and
 *   the aliases saved in this session.
 */
import type {
  Balance,
  Candidate,
  ConfirmAllResponse,
  Customer,
  CustomerActionResponse,
  Entry,
  MonthlySummary,
  Page,
  PageRow,
  PageWithRows,
  Reminder,
  ReminderSettings,
  RowEditResponse,
} from "../api/schemas";
import {
  balanceRecord,
  compareBalances,
  compareCodePoints,
  confirmedEntries,
  demoBalances,
  fifoSummary,
  sumPaisa,
} from "./demoFifo";
import { buildDirectory, matchName, nameKey, shouldAutoLink, type DirectoryEntry } from "./nameMatcher";
import { buildReminderMessage, buildShareLink, buildShareObject, proofFilename } from "./reminderText";
import type { DemoFixture } from "./validateFixture";

// ------------------------------------------------------------------ state

export interface DemoAlias {
  id: string;
  customer_id: string;
  alias: string;
  created_at: string;
}

export interface DemoState {
  reference_date: string;
  /** Recorded Backend times reused for records created in the demo. */
  clock: { created_at: string; approved_at: string };
  /** The sample page without rows; `row_counts` is recomputed on read. */
  page: Page;
  /** Stored row state; derived fields are recomputed by `rowView`. */
  rows: PageRow[];
  customers: Customer[];
  aliases: DemoAlias[];
  entries: Entry[];
  settings: Record<string, ReminderSettings>;
  reminders: Reminder[];
  /** Page-form sources of recorded entries whose proof the Backend could render. */
  recorded_proof_sources: string[];
  /** The recorded draft, reused when a new draft is identical to it. */
  recorded_draft: Reminder;
  seq: number;
}

const clone = <T>(value: T): T => JSON.parse(JSON.stringify(value)) as T;

const PAGE_SOURCE = /^page:([^:\s]+):row([1-9][0-9]*)$/;

/** A fresh deep copy of the recorded state; the fixture itself is never changed. */
export function initialDemoState(fixture: DemoFixture): DemoState {
  const fx = clone(fixture);
  const { rows: _rows, ...page } = fx.page;
  return {
    reference_date: fx.reference_date,
    clock: {
      created_at: fx.reminder_draft.created_at,
      approved_at: fx.reminder_approved.approved_at ?? fx.reminder_draft.created_at,
    },
    page,
    rows: fx.rows,
    customers: fx.customers,
    aliases: [],
    entries: fx.entries,
    settings: fx.reminder_settings,
    reminders: [],
    recorded_proof_sources: fx.entries.map((e) => e.source).filter((s) => PAGE_SOURCE.test(s)),
    recorded_draft: fx.reminder_draft,
    seq: 0,
  };
}

// ------------------------------------------------------------------ actions and outcomes

export type RowPatchBody = Record<string, unknown>;

export type DemoAction =
  | { type: "patchRow"; rowId: string; patch: unknown }
  | { type: "confirmRow"; rowId: string }
  | { type: "rejectRow"; rowId: string }
  | { type: "restoreRow"; rowId: string }
  | { type: "linkCustomer"; rowId: string; customerId: unknown; saveAlias?: unknown }
  | { type: "createCustomer"; rowId: string; name?: unknown; saveAlias?: unknown }
  | { type: "confirmAll"; acknowledgeTotalMismatch?: unknown }
  | { type: "draftReminder"; body: unknown }
  | { type: "editReminder"; reminderId: string; messageText: unknown }
  | { type: "discardReminder"; reminderId: string }
  | { type: "approveReminder"; reminderId: string }
  | { type: "addCustomer"; name: unknown }
  | { type: "renameCustomer"; customerId: string; name: unknown }
  | { type: "updateSettings"; customerId: string; body: unknown }
  | { type: "reset" };

/** A Backend error: `error_code`, HTTP status and the extra body fields the Backend adds. */
export interface DemoError {
  error_code: string;
  status: number;
  detail?: {
    missing_fields?: string[];
    reminder_id?: string;
    balance_paisa?: number;
    /** Set when the Backend message carries a value (e.g. the duplicate entry id). */
    message?: string;
  };
}

export type DemoBody =
  | PageRow
  | RowEditResponse
  | CustomerActionResponse
  | ConfirmAllResponse
  | Reminder
  | Customer
  | ReminderSettings
  | null;

export type DemoOutcome = { ok: true; status: 200 | 201; body: DemoBody } | { ok: false; error: DemoError };

export interface DemoResult {
  state: DemoState;
  outcome: DemoOutcome;
}

class Refusal extends Error {
  constructor(readonly error: DemoError) {
    super(error.error_code);
  }
}

const refuse = (status: number, error_code: string, detail?: DemoError["detail"]): never => {
  throw new Refusal(detail === undefined ? { error_code, status } : { error_code, status, detail });
};

// ------------------------------------------------------------------ small helpers

const FIELDS = ["date", "customer", "item", "amount_paisa", "type"] as const;
type FieldName = (typeof FIELDS)[number];
const UNCLEAR_FIELDS = FIELDS;
const CONFIDENCE_FIELDS = ["amount_paisa", "type", "date"] as const;
const MIN_AMOUNT_PAISA = 1;
const MAX_AMOUNT_PAISA = 999_999_999_999;
const MAX_CUSTOMER_LENGTH = 200;
const MAX_ITEM_LENGTH = 500;
const SHOP_NAME_MAX = 100;
const MESSAGE_TEXT_MAX = 1000;
const ISO_DATE = /^[0-9]{4}-[0-9]{2}-[0-9]{2}$/;
const LONE_SURROGATE = /[\uD800-\uDBFF](?![\uDC00-\uDFFF])|(?<![\uD800-\uDBFF])[\uDC00-\uDFFF]/;

const isObject = (v: unknown): v is Record<string, unknown> =>
  typeof v === "object" && v !== null && !Array.isArray(v);

const codePoints = (s: string): number => Array.from(s).length;

/** Deep equality of JSON values, independent of key order. */
export function jsonEqual(a: unknown, b: unknown): boolean {
  if (a === b) return true;
  if (Array.isArray(a) || Array.isArray(b)) {
    return Array.isArray(a) && Array.isArray(b) && a.length === b.length && a.every((x, i) => jsonEqual(x, b[i]));
  }
  if (!isObject(a) || !isObject(b)) return false;
  const ka = Object.keys(a);
  return ka.length === Object.keys(b).length && ka.every((k) => k in b && jsonEqual(a[k], b[k]));
}

function isRealIsoDate(text: string): boolean {
  if (!ISO_DATE.test(text)) return false;
  const [y, m, d] = text.split("-").map(Number);
  const t = new Date(Date.UTC(y, m - 1, d));
  return t.getUTCFullYear() === y && t.getUTCMonth() === m - 1 && t.getUTCDate() === d && y >= 1;
}

function nextId(state: DemoState, kind: string): string {
  state.seq += 1;
  return `demo-${kind}-${state.seq}`;
}

const activeCustomer = (state: DemoState, id: unknown): Customer | undefined =>
  state.customers.find((c) => c.id === id && !c.deleted);

const directory = (state: DemoState): DirectoryEntry[] => buildDirectory(state.customers, state.aliases);

function findRow(state: DemoState, rowId: string): PageRow {
  const row = state.rows.find((r) => r.row_id === rowId);
  return row ?? refuse(404, "ROW_NOT_FOUND");
}

function requireProposed(row: PageRow): void {
  if (row.status === "confirmed") refuse(409, "ROW_ALREADY_CONFIRMED");
  if (row.status === "rejected") refuse(409, "ROW_ALREADY_REJECTED");
}

// ------------------------------------------------------------------ row rules (row_rules.py)

/** Required fields still empty, in the order date, customer, amount, type. */
export function missingFields(row: PageRow): string[] {
  const f = row.fields;
  const missing: string[] = [];
  if (f.date.current === null) missing.push("date");
  if (row.customer_link.customer_id === null) missing.push("customer");
  if (f.amount_paisa.current === null || f.amount_paisa.current <= 0) missing.push("amount_paisa");
  if (f.type.current === null) missing.push("type");
  return missing;
}

/** First reason confirm-all skips a row, or null. */
export function ineligibleReason(row: PageRow): string | null {
  const missing = missingFields(row);
  if (missing.some((m) => m !== "customer")) return "ROW_INCOMPLETE";
  if (missing.includes("customer")) return "CUSTOMER_UNRESOLVED";
  if (UNCLEAR_FIELDS.some((n) => row.fields[n].unclear)) return "UNCLEAR_FIELD";
  if (CONFIDENCE_FIELDS.some((n) => row.fields[n].confidence !== "high")) return "LOW_CONFIDENCE";
  return null;
}

type PatchValues = Partial<{ date: string; customer: string; item: string; amount_paisa: number; type: "udhaar" | "jama" }>;

function validateText(value: unknown, minimum: number, maximum: number): string {
  if (typeof value !== "string") return refuse(422, "VALIDATION_ERROR");
  const stripped = value.trim();
  const n = codePoints(stripped);
  if (n < minimum || n > maximum) refuse(422, "VALIDATION_ERROR");
  return stripped;
}

/** `validate_patch`: the whole patch is checked before anything changes. */
export function validatePatch(raw: unknown): PatchValues {
  if (!isObject(raw)) return refuse(422, "VALIDATION_ERROR");
  const keys = Object.keys(raw);
  if (keys.some((k) => !(FIELDS as readonly string[]).includes(k))) refuse(422, "VALIDATION_ERROR");
  if (keys.length === 0) refuse(422, "NO_FIELDS_TO_UPDATE");
  if (keys.some((k) => raw[k] === null || raw[k] === undefined)) refuse(422, "VALIDATION_ERROR");
  const out: PatchValues = {};
  for (const name of FIELDS) {
    if (!(name in raw)) continue;
    const value = raw[name];
    if (name === "date") {
      const text = typeof value === "string" ? value.trim() : "";
      if (!isRealIsoDate(text)) refuse(422, "INVALID_DATE_FORMAT");
      out.date = text;
    } else if (name === "customer") {
      out.customer = validateText(value, 1, MAX_CUSTOMER_LENGTH);
    } else if (name === "item") {
      out.item = validateText(value, 0, MAX_ITEM_LENGTH);
    } else if (name === "amount_paisa") {
      if (typeof value !== "number" || !Number.isFinite(value)) refuse(422, "INVALID_AMOUNT");
      if (!Number.isInteger(value)) refuse(422, "FLOAT_MONEY_VALUE");
      const amount = value as number;
      if (amount < MIN_AMOUNT_PAISA || amount > MAX_AMOUNT_PAISA) refuse(422, "INVALID_AMOUNT");
      out.amount_paisa = amount;
    } else {
      if (value !== "udhaar" && value !== "jama") refuse(422, "INVALID_ENTRY_TYPE");
      out.type = value as "udhaar" | "jama";
    }
  }
  return out;
}

// ------------------------------------------------------------------ derived views (row_view.py)

function duplicateEntryIds(state: DemoState, row: PageRow): string[] {
  if (missingFields(row).length > 0) return [];
  const f = row.fields;
  return state.entries
    .filter(
      (e) =>
        e.status === "confirmed" &&
        !e.deleted &&
        e.customer_id === row.customer_link.customer_id &&
        e.amount_paisa === f.amount_paisa.current &&
        e.entry_type === f.type.current &&
        e.entry_date === f.date.current &&
        (row.entry_id === null || e.id !== row.entry_id),
    )
    .sort((a, b) => compareCodePoints(a.created_at, b.created_at) || compareCodePoints(a.id, b.id))
    .map((e) => e.id);
}

/** `row_read_model`: the stored row with every derived field recomputed. */
export function rowView(state: DemoState, row: PageRow, dir: DirectoryEntry[] = directory(state)): PageRow {
  const view = clone(row);
  const missing = missingFields(view);
  const cid = view.customer_link.customer_id;
  view.missing_fields = missing;
  view.complete = missing.length === 0;
  view.eligible_for_confirm_all = view.status === "proposed" && ineligibleReason(view) === null;
  view.customer_link.customer_name = cid === null ? null : (state.customers.find((c) => c.id === cid)?.name ?? null);
  view.match = view.status === "proposed" ? matchName(view.fields.customer.current, dir) : null;
  const entry = view.entry_id === null ? undefined : state.entries.find((e) => e.id === view.entry_id);
  view.entry_status = entry === undefined ? null : entry.status;
  view.duplicate_of_entry_ids = duplicateEntryIds(state, view);
  return view;
}

export function selectRows(state: DemoState): PageRow[] {
  const dir = directory(state);
  return [...state.rows].sort((a, b) => a.line_number - b.line_number).map((r) => rowView(state, r, dir));
}

export function selectRow(state: DemoState, rowId: string): PageRow | undefined {
  const row = state.rows.find((r) => r.row_id === rowId);
  return row === undefined ? undefined : rowView(state, row);
}

/** `GET .../customer-matches`: the live match for the row's written text. */
export function selectCustomerMatches(state: DemoState, rowId: string) {
  const row = state.rows.find((r) => r.row_id === rowId);
  return row === undefined ? undefined : matchName(row.fields.customer.current, directory(state));
}

function rowCounts(state: DemoState): Record<string, number> {
  const counts: Record<string, number> = { proposed: 0, confirmed: 0, rejected: 0 };
  for (const r of state.rows) counts[r.status] += 1;
  return counts;
}

export function selectPage(state: DemoState): Page {
  return { ...clone(state.page), row_counts: rowCounts(state) };
}

export function selectPageWithRows(state: DemoState): PageWithRows {
  return { ...selectPage(state), rows: selectRows(state) };
}

export const selectCustomers = (state: DemoState): Customer[] => clone(state.customers.filter((c) => !c.deleted));

export const selectEntries = (state: DemoState): Entry[] => clone(state.entries);

/** `GET /balances`: every non-deleted customer, recomputed from the entries. */
export const selectBalances = (state: DemoState): Balance[] =>
  demoBalances(state.customers, state.entries, state.reference_date);

export function selectBalance(state: DemoState, customerId: string): Balance | undefined {
  const c = activeCustomer(state, customerId);
  if (c === undefined) return undefined;
  const own = confirmedEntries(state.entries).filter((e) => e.customer_id === c.id);
  return balanceRecord(c.id, c.name, fifoSummary(own), state.reference_date);
}

/** `GET /summary` for a valid year (1..9999) and month (1..12); the caller validates input. */
export function selectSummary(
  state: DemoState,
  year: number,
  month: number,
  customerId: string | null = null,
): MonthlySummary {
  const pad = (n: number, w: number) => String(n).padStart(w, "0");
  const start = `${pad(year, 4)}-${pad(month, 2)}-01`;
  const next = month === 12 ? `${pad(year + 1, 4)}-01-01` : `${pad(year, 4)}-${pad(month + 1, 2)}-01`;
  const rows = confirmedEntries(state.entries).filter((e) => customerId === null || e.customer_id === customerId);
  const total = (type: string, inMonth: boolean) =>
    sumPaisa(
      rows
        .filter((e) => e.entry_type === type && e.entry_date < next && (!inMonth || e.entry_date >= start))
        .map((e) => e.amount_paisa),
    );
  const udhaar = total("udhaar", true);
  const jama = total("jama", true);
  return {
    year,
    month,
    customer_id: customerId,
    udhaar_total_paisa: udhaar,
    jama_total_paisa: jama,
    net_change_paisa: udhaar - jama,
    total_outstanding_paisa: total("udhaar", false) - total("jama", false),
  };
}

/** `resolve_proof`, limited to what the demo can know (see the module notes). */
function proofResolves(state: DemoState, source: string): boolean {
  const m = PAGE_SOURCE.exec(source);
  if (m === null) return false;
  if (m[1] === state.page.page_id) return state.rows.some((r) => r.line_number === Number(m[2]));
  return state.recorded_proof_sources.includes(source);
}

/** `GET /reminders/candidates` (all items; the caller paginates). */
export function selectCandidates(state: DemoState): Candidate[] {
  const counted = confirmedEntries(state.entries);
  return state.customers
    .filter((c) => !c.deleted)
    .map((c) => {
      const summary = fifoSummary(counted.filter((e) => e.customer_id === c.id));
      return { c, summary, record: balanceRecord(c.id, c.name, summary, state.reference_date) };
    })
    .filter((v) => v.summary.balance_paisa > 0 && !state.settings[v.c.id]?.do_not_remind)
    .sort((a, b) => compareBalances(a.record, b.record))
    .map(({ c, summary, record }) => {
      const approved = state.reminders
        .filter((r) => r.customer_id === c.id && r.status === "approved" && r.approved_at !== null)
        .map((r) => r.approved_at as string)
        .sort(compareCodePoints);
      return {
        customer_id: c.id,
        customer_name: c.name,
        balance_paisa: summary.balance_paisa,
        oldest_unpaid_date: record.oldest_unpaid_date ?? "",
        days_overdue: record.days_overdue,
        has_phone: Boolean(state.settings[c.id]?.phone),
        do_not_remind: false,
        proof_available: summary.oldest_unpaid !== null && proofResolves(state, summary.oldest_unpaid.source),
        last_approved_at: approved.length > 0 ? approved[approved.length - 1] : null,
        open_draft_id: state.reminders.find((r) => r.customer_id === c.id && r.status === "draft")?.reminder_id ?? null,
      };
    });
}

export function selectSettings(state: DemoState, customerId: string): ReminderSettings {
  return clone(
    state.settings[customerId] ?? { customer_id: customerId, do_not_remind: false, phone: null, has_phone: false },
  );
}

/** Reminders newest first (`created_at` desc, then id desc), optionally filtered. */
export function selectReminders(
  state: DemoState,
  filter: { status?: Reminder["status"]; customerId?: string } = {},
): Reminder[] {
  return clone(
    state.reminders
      .filter((r) => (filter.status === undefined || r.status === filter.status) &&
        (filter.customerId === undefined || r.customer_id === filter.customerId))
      .sort((a, b) => compareCodePoints(b.created_at, a.created_at) || compareCodePoints(b.reminder_id, a.reminder_id)),
  );
}

export function selectReminder(state: DemoState, reminderId: string): Reminder | undefined {
  const r = state.reminders.find((x) => x.reminder_id === reminderId);
  return r === undefined ? undefined : clone(r);
}

// ------------------------------------------------------------------ row operations (row_service.py)

function recomputePageStatus(state: DemoState): void {
  if (state.page.status !== "ready_for_review" && state.page.status !== "reviewed") return;
  state.page.status = state.rows.some((r) => r.status === "proposed") ? "ready_for_review" : "reviewed";
}

function patchRow(state: DemoState, rowId: string, patch: unknown): RowEditResponse {
  const row = findRow(state, rowId);
  requireProposed(row);
  const values = validatePatch(patch);
  for (const name of FIELDS) {
    if (!(name in values)) continue;
    const value = values[name as FieldName];
    const field = row.fields[name] as { current: unknown; confidence: string; unclear: boolean; edited: boolean };
    if (field.current === value) continue; // unchanged: nothing is touched
    field.current = value;
    field.confidence = "high";
    field.unclear = false;
    field.edited = true;
    if (name === "customer") {
      row.customer_link = { customer_id: null, customer_name: null, link_status: "unresolved" };
      const outcome = matchName(row.fields.customer.current, directory(state));
      if (shouldAutoLink(outcome)) {
        row.customer_link = {
          customer_id: outcome.candidates[0].customer_id,
          customer_name: outcome.candidates[0].customer_name,
          link_status: "auto_exact",
        };
      }
    }
  }
  return { ...rowView(state, row), notices: [] };
}

function rejectRow(state: DemoState, rowId: string): PageRow {
  const row = findRow(state, rowId);
  requireProposed(row);
  row.status = "rejected";
  recomputePageStatus(state);
  return rowView(state, row);
}

function restoreRow(state: DemoState, rowId: string): PageRow {
  const row = findRow(state, rowId);
  if (row.status !== "rejected") refuse(409, "ROW_NOT_REJECTED");
  row.status = "proposed";
  recomputePageStatus(state);
  return rowView(state, row);
}

/**
 * `_confirm_locked`: create the Entry (photo-sourced, so it starts proposed)
 * and confirm it with the duplicate check of `confirm_entry_record`.
 */
function confirmLocked(state: DemoState, row: PageRow): void {
  requireProposed(row);
  const missing = missingFields(row);
  if (missing.length > 0) refuse(422, "ROW_INCOMPLETE", { missing_fields: missing });
  const customer = activeCustomer(state, row.customer_link.customer_id) ?? refuse(404, "CUSTOMER_NOT_FOUND");
  const f = row.fields;
  const entry: Entry = {
    id: "",
    customer_id: customer.id,
    amount_paisa: f.amount_paisa.current as number,
    entry_type: f.type.current as "udhaar" | "jama",
    entry_date: f.date.current as string,
    source: `page:${state.page.page_id}:row${row.line_number}`,
    status: "proposed",
    notes: f.item.current,
    deleted: false,
    created_at: state.clock.created_at,
    confidence_amount: f.amount_paisa.confidence,
    confidence_type: f.type.confidence,
    confidence_date: f.date.confidence,
  };
  // Same key as the database unique index; the `deleted` flag is ignored.
  const conflict = state.entries.find(
    (e) =>
      e.status === "confirmed" &&
      e.customer_id === entry.customer_id &&
      e.amount_paisa === entry.amount_paisa &&
      e.entry_type === entry.entry_type &&
      e.entry_date === entry.entry_date &&
      e.source === entry.source,
  );
  if (conflict !== undefined) {
    refuse(409, "DUPLICATE_ENTRY", { message: `Duplicate of confirmed entry ${conflict.id}` });
  }
  entry.id = nextId(state, "entry");
  entry.status = "confirmed";
  state.entries.push(entry);
  row.status = "confirmed";
  row.entry_id = entry.id;
  recomputePageStatus(state);
}

function confirmRow(state: DemoState, rowId: string): PageRow {
  const row = findRow(state, rowId);
  confirmLocked(state, row);
  return rowView(state, row);
}

function confirmAll(state: DemoState, acknowledge: unknown): ConfirmAllResponse {
  if (state.page.arithmetic?.mismatch === true && acknowledge !== true) refuse(409, "TOTAL_MISMATCH_UNACKNOWLEDGED");
  const ids = state.rows
    .filter((r) => r.status === "proposed")
    .sort((a, b) => a.line_number - b.line_number)
    .map((r) => r.row_id);
  const confirmed: string[] = [];
  const skipped: { row_id: string; reason: string }[] = [];
  for (const id of ids) {
    const row = findRow(state, id);
    if (row.status !== "proposed") continue;
    const reason = ineligibleReason(row);
    if (reason !== null) {
      skipped.push({ row_id: id, reason });
      continue;
    }
    // Each row is its own transaction: a refused row leaves no change behind.
    const before = clone(state);
    try {
      confirmLocked(state, row);
      confirmed.push(id);
    } catch (err) {
      if (!(err instanceof Refusal)) throw err;
      Object.assign(state, before);
      skipped.push({ row_id: id, reason: err.error.error_code });
    }
  }
  return { confirmed, skipped, confirmed_count: confirmed.length, skipped_count: skipped.length };
}

/** `_maybe_save_alias`: store the written text unless it is redundant. */
function maybeSaveAlias(state: DemoState, row: PageRow, customer: Customer, saveAlias: boolean): boolean {
  if (!saveAlias) return false;
  const text = (row.fields.customer.current ?? "").trim();
  if (text === "") return false;
  const key = nameKey(text);
  const known = new Set([
    nameKey(customer.name),
    ...state.aliases.filter((a) => a.customer_id === customer.id).map((a) => nameKey(a.alias)),
  ]);
  if (known.has(key)) return false;
  state.aliases.push({ id: nextId(state, "alias"), customer_id: customer.id, alias: text, created_at: state.clock.created_at });
  return true;
}

function saveAliasFlag(value: unknown): boolean {
  if (value === undefined) return false;
  return typeof value === "boolean" ? value : refuse(422, "VALIDATION_ERROR");
}

function linkCustomer(state: DemoState, rowId: string, customerId: unknown, saveAlias: unknown): CustomerActionResponse {
  const save = saveAliasFlag(saveAlias);
  if (typeof customerId !== "string") refuse(422, "MISSING_REQUIRED_FIELD");
  const row = findRow(state, rowId);
  requireProposed(row);
  const customer = activeCustomer(state, customerId) ?? refuse(404, "CUSTOMER_NOT_FOUND");
  row.customer_link = { customer_id: customer.id, customer_name: customer.name, link_status: "shopkeeper" };
  const aliasSaved = maybeSaveAlias(state, row, customer, save);
  return { row: rowView(state, row), customer_id: customer.id, customer_created: false, alias_saved: aliasSaved };
}

function createCustomer(state: DemoState, rowId: string, name: unknown, saveAlias: unknown): CustomerActionResponse {
  const save = saveAliasFlag(saveAlias);
  const row = findRow(state, rowId);
  requireProposed(row);
  const given = name === undefined ? null : name;
  let chosen = typeof given === "string" ? given.trim() : "";
  if (given !== null && chosen === "") refuse(422, "VALIDATION_ERROR");
  if (chosen === "") {
    const suggestion = matchName(row.fields.customer.current, directory(state)).suggestion;
    chosen = suggestion ? suggestion.proposed_name : (row.fields.customer.current ?? "").trim();
  }
  const n = codePoints(chosen);
  if (n < 1 || n > MAX_CUSTOMER_LENGTH) refuse(422, "VALIDATION_ERROR");
  const customer: Customer = { id: nextId(state, "customer"), name: chosen, created_at: state.clock.created_at, deleted: false };
  state.customers.push(customer);
  row.customer_link = { customer_id: customer.id, customer_name: customer.name, link_status: "shopkeeper" };
  const aliasSaved = maybeSaveAlias(state, row, customer, save);
  return { row: rowView(state, row), customer_id: customer.id, customer_created: true, alias_saved: aliasSaved };
}

// ------------------------------------------------------------------ reminders (reminder_service.py)

/** `reminder_read`: share object, direction, approval fields from the stored state. */
function syncReminder(r: Reminder): Reminder {
  const approved = r.status === "approved";
  r.share = buildShareObject(r);
  r.direction = r.language === "urdu" ? "rtl" : "ltr";
  r.proof_url = r.share.proof_url;
  r.proof_filename = r.share.proof_filename;
  r.share_link = r.share.share_link;
  if (!approved) {
    r.approved_at = null;
    r.delivery = null;
  } else {
    r.delivery = "manual_share";
  }
  return r;
}

function draftReminder(state: DemoState, body: unknown): Reminder {
  const b = isObject(body) ? body : {};
  // reject_bad_money_fields: no reminder field holds money.
  for (const [key, value] of Object.entries(b)) {
    if (key.endsWith("_paisa") && !(typeof value === "number" && Number.isInteger(value))) {
      refuse(422, "VALIDATION_ERROR");
    }
  }
  const customerId = b.customer_id;
  if (typeof customerId !== "string" || customerId.trim() === "") refuse(422, "INVALID_REQUEST");
  let shopName: string | null = null;
  if ("shop_name" in b && b.shop_name !== null) {
    if (typeof b.shop_name !== "string") refuse(422, "INVALID_REQUEST");
    shopName = (b.shop_name as string).trim();
    const n = codePoints(shopName);
    if (n < 1 || n > SHOP_NAME_MAX) refuse(422, "INVALID_REQUEST");
  }
  const include = "include_proof_note" in b ? b.include_proof_note : true;
  if (typeof include !== "boolean") refuse(422, "INVALID_REQUEST");
  const language = b.language;
  if (language !== "urdu" && language !== "roman_urdu") return refuse(422, "INVALID_LANGUAGE");

  const customer = activeCustomer(state, customerId) ?? refuse(404, "CUSTOMER_NOT_FOUND");
  if (state.settings[customer.id]?.do_not_remind) refuse(409, "CUSTOMER_DO_NOT_REMIND");
  const summary = fifoSummary(confirmedEntries(state.entries).filter((e) => e.customer_id === customer.id));
  const oldest = summary.oldest_unpaid;
  if (summary.balance_paisa <= 0 || oldest === null) return refuse(409, "NO_BALANCE_DUE");
  const open = state.reminders.find((r) => r.customer_id === customer.id && r.status === "draft");
  if (open !== undefined) refuse(409, "DRAFT_ALREADY_OPEN", { reminder_id: open.reminder_id });

  const record = balanceRecord(customer.id, customer.name, summary, state.reference_date);
  const hasProof = proofResolves(state, oldest.source);
  const reminder: Reminder = syncReminder({
    reminder_id: "",
    customer_id: customer.id,
    customer_name: customer.name,
    status: "draft",
    language,
    direction: "ltr",
    shop_name: shopName,
    include_proof_note: include as boolean,
    message_text: buildReminderMessage(language, {
      customerName: customer.name,
      amountPaisa: summary.balance_paisa,
      oldestUnpaidDate: oldest.entry_date,
      shopName,
      includeProofSentence: (include as boolean) && hasProof,
    }),
    balance_paisa: summary.balance_paisa,
    oldest_unpaid_date: oldest.entry_date,
    days_overdue: record.days_overdue,
    proof_available: hasProof,
    proof_url: null,
    proof_filename: hasProof ? proofFilename(customer.name, customer.id) : null,
    share_link: null,
    share: { share_link: null, share_text: null, proof_url: null, proof_filename: null, proof_content_type: null },
    approved_at: null,
    delivery: null,
    created_at: state.clock.created_at,
  });
  const recorded = state.recorded_draft;
  const sameAsRecorded =
    !state.reminders.some((r) => r.reminder_id === recorded.reminder_id) &&
    jsonEqual(
      syncReminder({ ...clone(reminder), reminder_id: recorded.reminder_id, created_at: recorded.created_at }),
      syncReminder(clone(recorded)),
    );
  reminder.reminder_id = sameAsRecorded ? recorded.reminder_id : nextId(state, "reminder");
  reminder.created_at = sameAsRecorded ? recorded.created_at : state.clock.created_at;
  state.reminders.push(syncReminder(reminder));
  return clone(reminder);
}

function findDraft(state: DemoState, reminderId: string): Reminder {
  const r = state.reminders.find((x) => x.reminder_id === reminderId) ?? refuse(404, "REMINDER_NOT_FOUND");
  if (r.status !== "draft") refuse(409, "REMINDER_NOT_DRAFT");
  return r;
}

function editReminder(state: DemoState, reminderId: string, text: unknown): Reminder {
  const r = findDraft(state, reminderId);
  if (
    typeof text !== "string" ||
    text.trim() === "" ||
    codePoints(text) > MESSAGE_TEXT_MAX ||
    LONE_SURROGATE.test(text)
  ) {
    refuse(422, "MESSAGE_TEXT_INVALID");
  }
  r.message_text = text as string; // exactly as supplied, no trimming
  return clone(syncReminder(r));
}

function discardReminder(state: DemoState, reminderId: string): Reminder {
  const r = findDraft(state, reminderId);
  r.status = "discarded";
  return clone(syncReminder(r));
}

function approveReminder(state: DemoState, reminderId: string): Reminder {
  const r = findDraft(state, reminderId);
  const customer = activeCustomer(state, r.customer_id) ?? refuse(404, "CUSTOMER_NOT_FOUND");
  const settings = state.settings[customer.id];
  if (settings?.do_not_remind) refuse(409, "CUSTOMER_DO_NOT_REMIND");
  const summary = fifoSummary(confirmedEntries(state.entries).filter((e) => e.customer_id === customer.id));
  const oldest = summary.oldest_unpaid;
  if (oldest === null || summary.balance_paisa !== r.balance_paisa || oldest.entry_date !== r.oldest_unpaid_date) {
    refuse(409, "REMINDER_STALE", { balance_paisa: summary.balance_paisa });
  }
  r.status = "approved";
  r.approved_at = state.clock.approved_at;
  r.share_link = buildShareLink(r.message_text, settings?.phone ?? null);
  return clone(syncReminder(r));
}

// ------------------------------------------------------------------ customers (routers/customers.py)

/** `_non_blank`: any string that is not only whitespace; stored exactly as given. */
function customerName(name: unknown): string {
  if (typeof name !== "string" || name.trim() === "") return refuse(422, "VALIDATION_ERROR");
  return name;
}

function addCustomer(state: DemoState, name: unknown): Customer {
  const customer: Customer = {
    id: nextId(state, "customer"),
    name: customerName(name),
    created_at: state.clock.created_at,
    deleted: false,
  };
  state.customers.push(customer);
  return clone(customer);
}

function renameCustomer(state: DemoState, customerId: string, name: unknown): Customer {
  const customer = activeCustomer(state, customerId) ?? refuse(404, "CUSTOMER_NOT_FOUND");
  customer.name = customerName(name);
  return clone(customer);
}

// ------------------------------------------------------------------ reminder settings (settings_service.py)

/** Arabic-Indic and Extended Arabic-Indic digits to ASCII (`normalise_digits`). */
const asciiDigits = (s: string): string =>
  s.replace(/[\u0660-\u0669\u06F0-\u06F9]/g, (c) => String((c.codePointAt(0) as number) & 0xf));

/** `normalise_phone` with the default country code 92; null when invalid. */
export function normalisePhone(raw: string, countryCode = "92"): string | null {
  let s = asciiDigits(raw).replace(/[\s\-()]/g, "");
  if (s.startsWith("+")) s = s.slice(1);
  if (!/^[0-9]+$/.test(s)) return null;
  if (s.startsWith("00")) s = s.slice(2);
  if (s.startsWith("0")) s = countryCode + s.slice(1);
  return s.length >= 8 && s.length <= 15 && s[0] !== "0" ? s : null;
}

function updateSettings(state: DemoState, customerId: string, body: unknown): ReminderSettings {
  activeCustomer(state, customerId) ?? refuse(404, "CUSTOMER_NOT_FOUND");
  const b = isObject(body) ? body : {};
  if (typeof b.do_not_remind !== "boolean") refuse(422, "VALIDATION_ERROR");
  const dnr = b.do_not_remind as boolean;
  const old = selectSettings(state, customerId);
  let phone = old.phone;
  if ("phone" in b) {
    if (b.phone === null) phone = null;
    else if (typeof b.phone === "string") phone = normalisePhone(b.phone) ?? refuse(422, "INVALID_PHONE");
    else refuse(422, "INVALID_PHONE");
  }
  if (dnr && !old.do_not_remind) {
    for (const r of state.reminders) {
      if (r.customer_id === customerId && r.status === "draft") syncReminder(Object.assign(r, { status: "discarded" }));
    }
  }
  const view: ReminderSettings = { customer_id: customerId, do_not_remind: dnr, phone, has_phone: phone !== null };
  state.settings[customerId] = view;
  return clone(view);
}

// ------------------------------------------------------------------ reducer and store

function run(state: DemoState, action: Exclude<DemoAction, { type: "reset" }>): { status: 200 | 201; body: DemoBody } {
  switch (action.type) {
    case "patchRow":
      return { status: 200, body: patchRow(state, action.rowId, action.patch) };
    case "confirmRow":
      return { status: 200, body: confirmRow(state, action.rowId) };
    case "rejectRow":
      return { status: 200, body: rejectRow(state, action.rowId) };
    case "restoreRow":
      return { status: 200, body: restoreRow(state, action.rowId) };
    case "linkCustomer":
      return { status: 200, body: linkCustomer(state, action.rowId, action.customerId, action.saveAlias) };
    case "createCustomer":
      return { status: 201, body: createCustomer(state, action.rowId, action.name, action.saveAlias) };
    case "confirmAll":
      return { status: 200, body: confirmAll(state, action.acknowledgeTotalMismatch) };
    case "draftReminder":
      return { status: 201, body: draftReminder(state, action.body) };
    case "editReminder":
      return { status: 200, body: editReminder(state, action.reminderId, action.messageText) };
    case "discardReminder":
      return { status: 200, body: discardReminder(state, action.reminderId) };
    case "approveReminder":
      return { status: 200, body: approveReminder(state, action.reminderId) };
    case "addCustomer":
      return { status: 201, body: addCustomer(state, action.name) };
    case "renameCustomer":
      return { status: 200, body: renameCustomer(state, action.customerId, action.name) };
    case "updateSettings":
      return { status: 200, body: updateSettings(state, action.customerId, action.body) };
  }
}

/**
 * Pure reducer: never mutates `state`. A refused action returns the same
 * state object and the Backend error; `reset` returns the recorded state.
 */
export function reduceDemo(fixture: DemoFixture, state: DemoState, action: DemoAction): DemoResult {
  if (action.type === "reset") {
    return { state: initialDemoState(fixture), outcome: { ok: true, status: 200, body: null } };
  }
  const next = clone(state);
  try {
    const { status, body } = run(next, action);
    return { state: next, outcome: { ok: true, status, body } };
  } catch (err) {
    if (err instanceof Refusal) return { state, outcome: { ok: false, error: err.error } };
    throw err;
  }
}

export interface DemoStore {
  /** The current state. Treat it as read-only; use the `select*` functions for responses. */
  getState(): DemoState;
  dispatch(action: DemoAction): DemoOutcome;
  /** Discard every change; returns the recorded state (a deep copy of the fixture state). */
  reset(): DemoState;
}

/** A new store on a deep copy of the fixture; it never reflects an earlier store. */
export function createDemoStore(fixture: DemoFixture): DemoStore {
  const recorded = clone(fixture);
  let state = initialDemoState(recorded);
  return {
    getState: () => state,
    dispatch(action) {
      const result = reduceDemo(recorded, state, action);
      state = result.state;
      return result.outcome;
    },
    reset() {
      state = initialDemoState(recorded);
      return state;
    },
  };
}
