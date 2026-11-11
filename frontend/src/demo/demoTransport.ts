/**
 * Demo_Adapter (Requirements 20.5, 20.6, 20.9, 20.20).
 *
 * A Transport (same signature as `fetch`) that answers every API_Client call
 * from the Demo_Store. It returns real `Response` objects in the Backend's
 * shapes and status codes, so the API_Client parses and normalises demo
 * traffic on exactly the live code path. Nothing here touches the network or
 * web storage.
 *
 * Error bodies: `message` and `message_ur` come from the fixture's recorded
 * Backend errors when that code was recorded; otherwise from the Frontend
 * Error_Catalog (English and Urdu), because the fixture holds no Backend text
 * for that code. Extra fields (`missing_fields`, `reminder_id`,
 * `balance_paisa`, `page_id`) are added as the Backend adds them.
 *
 * Not handled (no recorded data to answer from, so the request rejects like
 * an unhandled route): `POST /pages`, `POST /pages/{id}/read`, `/imports*`
 * and `POST /queries`.
 */
import type { Transport } from "../api/transport";
import { apiBaseUrl } from "../config/env";
import { renderErrorText } from "../i18n/errorCatalog";
import { DEMO_ASSET_URLS } from "./assetUrls";
import { compareCodePoints, confirmedEntries, fifoSummary } from "./demoFifo";
import {
  selectBalance,
  selectBalances,
  selectCandidates,
  selectCustomerMatches,
  selectCustomers,
  selectEntries,
  selectPage,
  selectReminder,
  selectReminders,
  selectRow,
  selectRows,
  selectSettings,
  selectSummary,
  type DemoAction,
  type DemoError,
  type DemoState,
  type DemoStore,
} from "./demoStore";
import { buildDirectory, matchName } from "./nameMatcher";
import type { DemoFixture } from "./validateFixture";

const inlineAssets = import.meta.glob<string>("./assets/*.png", {
  eager: true,
  query: "?inline",
  import: "default",
});

/** PNG bytes of a bundled asset, decoded from its inline data URL (no request). */
export function demoAssetBytes(name: string): Uint8Array<ArrayBuffer> | undefined {
  const dataUrl = inlineAssets[`./assets/${name}`];
  if (typeof dataUrl !== "string") return undefined;
  const comma = dataUrl.indexOf(",");
  const binary = atob(dataUrl.slice(comma + 1));
  const bytes = new Uint8Array(binary.length);
  for (let i = 0; i < binary.length; i += 1) bytes[i] = binary.charCodeAt(i);
  return bytes;
}

// ------------------------------------------------------------------ responses

class HttpRefusal extends Error {
  constructor(readonly error: DemoError, readonly extra: Record<string, unknown> = {}) {
    super(error.error_code);
  }
}

const fail = (status: number, error_code: string, extra?: Record<string, unknown>): never => {
  throw new HttpRefusal({ error_code, status }, extra);
};

const jsonResponse = (status: number, body: unknown): Response =>
  new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });

/** The Backend error body for a refusal, with recorded Backend text where the fixture has it. */
export function errorBody(fixture: DemoFixture, err: DemoError, extra: Record<string, unknown> = {}) {
  const recorded = Object.hasOwn(fixture.errors, err.error_code) ? fixture.errors[err.error_code].body : undefined;
  const detail = err.detail ?? {};
  let message = detail.message ?? recorded?.message ?? renderErrorText(err.error_code, "en", detail);
  let messageUr = recorded?.message_ur ?? renderErrorText(err.error_code, "ur", detail);
  if (err.error_code === "ROW_INCOMPLETE" && detail.missing_fields !== undefined && recorded !== undefined) {
    // The Backend lists the missing fields after the last ": ".
    const list = detail.missing_fields.join(", ");
    const swap = (text: string) => (text.includes(": ") ? `${text.slice(0, text.lastIndexOf(": "))}: ${list}` : text);
    message = swap(message);
    messageUr = swap(messageUr);
  }
  const body: Record<string, unknown> = { error_code: err.error_code, message, message_ur: messageUr, ...extra };
  if (detail.missing_fields !== undefined) body.missing_fields = detail.missing_fields;
  if (detail.reminder_id !== undefined) body.reminder_id = detail.reminder_id;
  if (detail.balance_paisa !== undefined) body.balance_paisa = detail.balance_paisa;
  return body;
}

// ------------------------------------------------------------------ request parsing

interface DemoRequest {
  method: string;
  segments: string[];
  query: URLSearchParams;
  body: unknown;
}

/** Splits `/path?query#hash` without a dummy base URL (no URL literal in `src/`, Requirement 16.2). */
function splitPathAndQuery(rest: string): { pathname: string; query: URLSearchParams } {
  const noHash = rest.split("#", 1)[0];
  const q = noHash.indexOf("?");
  return q < 0
    ? { pathname: noHash, query: new URLSearchParams() }
    : { pathname: noHash.slice(0, q), query: new URLSearchParams(noHash.slice(q + 1)) };
}
function readJson(init: RequestInit): unknown {
  if (init.body === undefined || init.body === null) return undefined;
  if (typeof init.body !== "string") return fail(415, "UNSUPPORTED_MEDIA_TYPE");
  try {
    return JSON.parse(init.body) as unknown;
  } catch {
    return fail(422, "VALIDATION_ERROR");
  }
}

const DIGITS = /^[0-9]+$/;

/** `get_pagination`: limit 1..200 (default 50), offset >= 0 (default 0), digit strings only. */
function paging(query: URLSearchParams): { limit: number; offset: number } {
  const parse = (name: string, fallback: number, min: number, max?: number) => {
    const raw = query.get(name);
    if (raw === null) return fallback;
    if (!DIGITS.test(raw)) return fail(422, "INVALID_PAGINATION");
    const value = Number(raw);
    if (value < min || (max !== undefined && value > max)) fail(422, "INVALID_PAGINATION");
    return value;
  };
  return { limit: parse("limit", 50, 1, 200), offset: parse("offset", 0, 0) };
}

function paginate<T>(items: T[], query: URLSearchParams) {
  const { limit, offset } = paging(query);
  return { items: items.slice(offset, offset + limit), total: items.length, limit, offset };
}

/** `_blank_to_none` plus an allowed-values check. */
function statusFilter<T extends string>(query: URLSearchParams, allowed: readonly T[], code: string): T | undefined {
  const raw = query.get("status");
  if (raw === null || raw.trim() === "") return undefined;
  return (allowed as readonly string[]).includes(raw) ? (raw as T) : fail(422, code);
}

// ------------------------------------------------------------------ proof

/**
 * The asset file of a reminder's proof: the recorded proof image for the
 * recorded customer, otherwise the line crop of the customer's oldest unpaid
 * row on the sample page; undefined when the demo has no such image.
 */
export function proofAsset(state: DemoState, fixture: DemoFixture, reminderId: string): string | undefined {
  const r = state.reminders.find((x) => x.reminder_id === reminderId);
  if (r === undefined || r.proof_filename === null) return undefined;
  if (r.customer_id === fixture.reminder_draft.customer_id) return fixture.assets.proof;
  const own = confirmedEntries(state.entries).filter((e) => e.customer_id === r.customer_id);
  const m = /^page:([^:\s]+):row([1-9][0-9]*)$/.exec(fifoSummary(own).oldest_unpaid?.source ?? "");
  if (m === null || m[1] !== state.page.page_id) return undefined;
  const row = state.rows.find((x) => x.line_number === Number(m[2]));
  return row === undefined ? undefined : fixture.assets.crops[row.row_id];
}

// ------------------------------------------------------------------ routes

type Reply = { status: number; json?: unknown; bytes?: Uint8Array<ArrayBuffer>; headers?: Record<string, string> };

export interface DemoTransportOptions {
  /** The API_Base_URL the client prefixes; default the configured one. */
  baseUrl?: string;
}

export function createDemoTransport(store: DemoStore, fixture: DemoFixture, opts: DemoTransportOptions = {}): Transport {
  const base = opts.baseUrl ?? apiBaseUrl();
  const pageId = () => store.getState().page.page_id;

  const dispatch = (action: DemoAction): Reply => {
    const outcome = store.dispatch(action);
    if (!outcome.ok) throw new HttpRefusal(outcome.error);
    return { status: outcome.status, json: outcome.body };
  };

  const png = (name: string | undefined, headers: Record<string, string> = {}): Reply => {
    const bytes = name === undefined ? undefined : demoAssetBytes(name);
    return bytes === undefined ? fail(404, "PAGE_IMAGE_MISSING") : { status: 200, bytes, headers };
  };

  function requirePage(id: string): void {
    if (id !== pageId()) fail(404, "PAGE_NOT_FOUND");
  }

  function requireRow(rowId: string) {
    return selectRow(store.getState(), rowId) ?? fail(404, "ROW_NOT_FOUND");
  }

  function proof(reminderId: string, download: boolean): Reply {
    const state = store.getState();
    const r = selectReminder(state, reminderId) ?? fail(404, "REMINDER_NOT_FOUND");
    const asset = proofAsset(state, fixture, reminderId);
    if (r.proof_filename === null || asset === undefined || demoAssetBytes(asset) === undefined) {
      return fail(404, "PROOF_NOT_AVAILABLE");
    }
    const disposition = `${download ? "attachment" : "inline"}; filename="${r.proof_filename}"`;
    return png(asset, { "Content-Disposition": disposition });
  }

  function pages(req: DemoRequest): Reply | undefined {
    const { method, segments: s, query, body } = req;
    const state = store.getState();
    if (s.length === 1 && method === "GET") {
      const status = statusFilter(query, ["queued", "reading", "pending_read", "ready_for_review", "reviewed"], "VALIDATION_ERROR");
      const page = selectPage(state);
      return { status: 200, json: paginate(status === undefined || page.status === status ? [page] : [], query) };
    }
    if (s.length < 2) return undefined;
    const id = s[1];
    if (s.length === 2 && method === "GET") {
      requirePage(id);
      return { status: 200, json: selectPage(state) };
    }
    if (s.length === 3 && method === "GET" && s[2] === "image") {
      requirePage(id);
      return png(fixture.assets.page_photo);
    }
    if (s.length === 3 && method === "GET" && s[2] === "audit-report") {
      requirePage(id);
      return fail(409, "REPORT_NOT_AVAILABLE", { page_id: id });
    }
    if (s.length === 3 && method === "POST" && s[2] === "confirm-all") {
      requirePage(id);
      const b = body === undefined ? {} : body;
      if (typeof b !== "object" || b === null || Array.isArray(b)) return fail(422, "VALIDATION_ERROR");
      return dispatch({ type: "confirmAll", acknowledgeTotalMismatch: (b as Record<string, unknown>).acknowledge_total_mismatch });
    }
    if (s[2] !== "rows") return undefined;
    if (s.length === 3 && method === "GET") {
      requirePage(id);
      const status = statusFilter(query, ["proposed", "confirmed", "rejected"], "VALIDATION_ERROR");
      const rows = selectRows(state).filter((r) => status === undefined || r.status === status);
      return { status: 200, json: paginate(rows, query) };
    }
    const rowId = s[3];
    if (rowId === undefined) return undefined;
    const action = s[4];
    if (s.length === 4 && method === "GET") {
      requirePage(id);
      return { status: 200, json: requireRow(rowId) };
    }
    if (s.length === 4 && method === "PATCH") {
      requirePage(id);
      return dispatch({ type: "patchRow", rowId, patch: body });
    }
    if (s.length !== 5) return undefined;
    if (method === "POST" && (action === "confirm" || action === "reject" || action === "restore")) {
      requirePage(id);
      const type = action === "confirm" ? "confirmRow" : action === "reject" ? "rejectRow" : "restoreRow";
      return dispatch({ type, rowId });
    }
    if (method === "GET" && action === "customer-matches") {
      requirePage(id);
      return { status: 200, json: selectCustomerMatches(state, rowId) ?? fail(404, "ROW_NOT_FOUND") };
    }
    if (method === "GET" && action === "crop") {
      requirePage(id);
      requireRow(rowId);
      return png(fixture.assets.crops[rowId]);
    }
    if (method === "POST" && action === "customer") {
      requirePage(id);
      const b = (typeof body === "object" && body !== null ? body : {}) as Record<string, unknown>;
      if (b.action === "link") return dispatch({ type: "linkCustomer", rowId, customerId: b.customer_id, saveAlias: b.save_alias });
      if (b.action === "create_new") return dispatch({ type: "createCustomer", rowId, name: b.name, saveAlias: b.save_alias });
      return fail(422, "VALIDATION_ERROR");
    }
    return undefined;
  }

  function customers(req: DemoRequest): Reply | undefined {
    const { method, segments: s, body } = req;
    const state = store.getState();
    const name = (body as Record<string, unknown> | undefined)?.name;
    if (s.length === 1 && method === "GET") return { status: 200, json: selectCustomers(state) };
    if (s.length === 1 && method === "POST") return dispatch({ type: "addCustomer", name });
    const id = s[1];
    if (s.length === 2 && method === "GET") {
      return { status: 200, json: selectCustomers(state).find((c) => c.id === id) ?? fail(404, "CUSTOMER_NOT_FOUND") };
    }
    if (s.length === 2 && method === "PATCH") return dispatch({ type: "renameCustomer", customerId: id, name });
    if (s.length === 3 && s[2] === "audit" && method === "GET") {
      // The fixture records no audit trail; an existing customer has an empty history in the demo.
      if (!state.customers.some((c) => c.id === id)) fail(404, "CUSTOMER_NOT_FOUND");
      return { status: 200, json: [] };
    }
    if (s.length === 3 && s[2] === "reminder-settings") {
      if (method === "GET") {
        if (!selectCustomers(state).some((c) => c.id === id)) fail(404, "CUSTOMER_NOT_FOUND");
        return { status: 200, json: selectSettings(state, id) };
      }
      if (method === "PUT") return dispatch({ type: "updateSettings", customerId: id, body });
    }
    return undefined;
  }

  function reminders(req: DemoRequest): Reply | undefined {
    const { method, segments: s, query, body } = req;
    const state = store.getState();
    if (s.length === 2 && s[1] === "candidates" && method === "GET") {
      return { status: 200, json: paginate(selectCandidates(state), query) };
    }
    if (s.length === 2 && s[1] === "drafts" && method === "POST") return dispatch({ type: "draftReminder", body });
    if (s.length === 1 && method === "GET") {
      const status = statusFilter(query, ["draft", "approved", "discarded"], "INVALID_STATUS");
      const customerId = query.get("customer_id") ?? undefined;
      return { status: 200, json: paginate(selectReminders(state, { status, customerId }), query) };
    }
    const id = s[1];
    if (id === undefined) return undefined;
    if (s.length === 2 && method === "GET") {
      return { status: 200, json: selectReminder(state, id) ?? fail(404, "REMINDER_NOT_FOUND") };
    }
    if (s.length === 2 && method === "PATCH") {
      const text = (body as Record<string, unknown> | undefined)?.message_text;
      return dispatch({ type: "editReminder", reminderId: id, messageText: text });
    }
    if (s.length === 3 && method === "POST" && s[2] === "discard") return dispatch({ type: "discardReminder", reminderId: id });
    if (s.length === 3 && method === "POST" && s[2] === "approve") return dispatch({ type: "approveReminder", reminderId: id });
    if (s.length === 3 && method === "GET" && s[2] === "proof") return proof(id, query.get("download") === "true");
    return undefined;
  }

  function route(req: DemoRequest): Reply | undefined {
    const { method, segments: s, query } = req;
    const state = store.getState();
    switch (s[0]) {
      case "pages":
        return pages(req);
      case "customers":
        return customers(req);
      case "reminders":
        return reminders(req);
      case "customer-matches":
        if (s.length !== 1 || method !== "GET") return undefined;
        if (query.get("name") === null) return fail(422, "MISSING_REQUIRED_FIELD");
        return { status: 200, json: matchName(query.get("name"), buildDirectory(state.customers, state.aliases)) };
      case "balances":
        if (method !== "GET") return undefined;
        if (s.length === 1) return { status: 200, json: selectBalances(state) };
        if (s.length === 2) return { status: 200, json: selectBalance(state, s[1]) ?? fail(404, "CUSTOMER_NOT_FOUND") };
        return undefined;
      case "entries": {
        if (method !== "GET") return undefined;
        if (s.length === 1) {
          const status = statusFilter(query, ["proposed", "confirmed"], "VALIDATION_ERROR");
          const customerId = query.get("customer_id");
          const list = selectEntries(state)
            .filter((e) => !e.deleted && (customerId === null || e.customer_id === customerId))
            .filter((e) => status === undefined || e.status === status)
            .sort(
              (a, b) =>
                compareCodePoints(a.entry_date, b.entry_date) ||
                compareCodePoints(a.created_at, b.created_at) ||
                compareCodePoints(a.id, b.id),
            );
          return { status: 200, json: list };
        }
        if (s.length === 3 && s[2] === "audit") {
          if (!state.entries.some((e) => e.id === s[1])) fail(404, "ENTRY_NOT_FOUND");
          return { status: 200, json: [] };
        }
        return undefined;
      }
      case "summary": {
        if (s.length !== 1 || method !== "GET") return undefined;
        const y = query.get("year");
        const m = query.get("month");
        const ok = (v: string | null): v is string => v !== null && /^[0-9]{1,4}$/.test(v);
        if (!ok(y) || !ok(m)) return fail(422, "INVALID_MONTH_FORMAT");
        const [year, month] = [Number(y), Number(m)];
        if (year < 1 || year > 9999 || month < 1 || month > 12) return fail(422, "INVALID_MONTH_FORMAT");
        const customerId = query.get("customer_id");
        if (customerId !== null && !selectCustomers(state).some((c) => c.id === customerId)) {
          fail(404, "CUSTOMER_NOT_FOUND");
        }
        return { status: 200, json: selectSummary(state, year, month, customerId) };
      }
      default:
        return undefined;
    }
  }

  return async (url, init) => {
    const method = (init.method ?? "GET").toUpperCase();
    const unhandled = () => new Error(`Unhandled demo request: ${method} ${url}`);
    if (init.signal?.aborted) throw new DOMException("The operation was aborted.", "AbortError");
    if (!url.startsWith(base + "/")) throw unhandled();
    const { pathname, query } = splitPathAndQuery(url.slice(base.length));
    const segments = pathname.split("/").slice(1).map(decodeURIComponent);
    if (segments.some((x) => x === "")) throw unhandled();
    let reply: Reply | undefined;
    try {
      reply = route({ method, segments, query, body: readJson(init) });
    } catch (err) {
      if (err instanceof HttpRefusal) return jsonResponse(err.error.status, errorBody(fixture, err.error, err.extra));
      throw err;
    }
    if (reply === undefined) throw unhandled();
    if (reply.bytes !== undefined) {
      return new Response(reply.bytes, { status: reply.status, headers: { "Content-Type": "image/png", ...reply.headers } });
    }
    return jsonResponse(reply.status, reply.json);
  };
}

/**
 * `resolveImageUrl` in Demo Mode: Backend image paths map to bundled asset
 * URLs (same origin). An unknown path gives an empty data URL, which fails to
 * load without any request, so the screen shows its placeholder.
 */
export function demoImageResolver(
  store: DemoStore,
  fixture: DemoFixture,
  assets: Readonly<Record<string, string>> = DEMO_ASSET_URLS,
) {
  return (path: string): string => {
    const s = path.split("?")[0].split("/").slice(1).map(decodeURIComponent);
    let name: string | undefined;
    if (s[0] === "pages" && s[1] === fixture.page.page_id && s.length === 3 && s[2] === "image") name = fixture.assets.page_photo;
    else if (s[0] === "pages" && s.length === 5 && s[2] === "rows" && s[4] === "crop") name = fixture.assets.crops[s[3]];
    else if (s[0] === "reminders" && s.length === 3 && s[2] === "proof") name = proofAsset(store.getState(), fixture, s[1]);
    return (name !== undefined && assets[name]) || "data:,";
  };
}
