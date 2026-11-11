import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { describe, expect, it } from "vitest";
import { z } from "zod";
import * as S from "../../src/api/schemas";
import { DATA_FILES, fixtures, ids, pngBytes } from "./fixtures";
import { createMockState, errorResponse, refreshRow } from "./handler";
import { shareLink } from "./texts";
import { createMockTransport } from "./transport";

const BASE = "http://localhost:8000";
const json = (body: unknown): RequestInit => ({
  method: "POST",
  headers: { "Content-Type": "application/json" },
  body: JSON.stringify(body),
});

function setup() {
  const mock = createMockTransport();
  const call = async (path: string, init: RequestInit = {}) => {
    const res = await mock.transport(BASE + path, init);
    const type = res.headers.get("Content-Type") ?? "";
    const body: unknown = type.startsWith("application/json") ? await res.json() : await res.arrayBuffer();
    return { status: res.status, body: body as any, headers: res.headers };
  };
  return { ...mock, call };
}

describe("Mock_Backend data files", () => {
  it.each(Object.entries(DATA_FILES))("%s parses with the live zod schema and has no unknown keys", (_name, file) => {
    const parsed = (file.schema as z.ZodType).safeParse(file.data);
    expect(parsed.error?.issues ?? []).toEqual([]);
    expect(parsed.data).toEqual(file.data);
  });

  it("covers the review cases: low amount, unclear field, unresolved link with two candidates, clean row", () => {
    const [clean, low, unclear, unresolved] = fixtures.page.rows;
    expect(fixtures.page.rows).toHaveLength(4);
    expect(clean.eligible_for_confirm_all).toBe(true);
    expect(low.fields.amount_paisa.confidence).toBe("low");
    expect(unclear.fields.item).toMatchObject({ unclear: true, current: null });
    expect(unresolved.customer_link.link_status).toBe("unresolved");
    expect(unresolved.match?.candidates).toHaveLength(2);
    expect(fixtures.page.arithmetic?.mismatch).toBe(true);
  });

  it("has an advance and a zero balance, and every balance is the sum of its entries", () => {
    expect(fixtures.balances.some((b) => b.is_advance && b.balance_paisa < 0)).toBe(true);
    expect(fixtures.balances.some((b) => b.balance_paisa === 0)).toBe(true);
    for (const b of fixtures.balances) {
      const sum = fixtures.entries
        .filter((e) => e.customer_id === b.customer_id && e.status === "confirmed")
        .reduce((s, e) => s + (e.entry_type === "udhaar" ? e.amount_paisa : -e.amount_paisa), 0);
      expect(sum).toBe(b.balance_paisa);
    }
  });

  it("has one query answer per intent kind and nulls in the audit report", () => {
    const kinds = new Set(Object.values(fixtures.queries).map((q) => q.answer.intent.kind));
    expect([...kinds].sort()).toEqual(["customer_balance", "top_overdue", "total_outstanding", "unknown"]);
    expect(fixtures.auditReport.totals.written_total_paisa).toBeNull();
    expect(fixtures.auditReport.reference_date).toBeNull();
    expect(fixtures.importRecord.rejected_files).toHaveLength(1);
  });

  it("decodes the three images as PNG", () => {
    for (const name of ["page_image", "crop", "proof"] as const) {
      expect([...pngBytes(name).slice(0, 8)]).toEqual([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a]);
    }
  });

  it("has a real error body with message_ur for every page-review error code in messages.py", () => {
    const source = readFileSync(resolve(process.cwd(), "../backend/app/services/messages.py"), "utf8");
    const enumBlock = source.slice(source.indexOf("class ErrorCode"), source.indexOf("# notice (inside a 200 response)"));
    const codes = [...enumBlock.matchAll(/^\s+([A-Z_]+) = "\1"$/gm)].map((m) => m[1]);
    expect(codes.length).toBeGreaterThan(50);
    const bodies = Object.values(fixtures.errors).map((e) => e.body);
    for (const code of codes) {
      const body = bodies.find((b) => b.error_code === code);
      expect(body, code).toBeDefined();
      // DUPLICATE_ENTRY and ALIAS_ALREADY_EXISTS come from ledger-core without message_ur.
      if (code !== "DUPLICATE_ENTRY" && code !== "ALIAS_ALREADY_EXISTS") expect(body?.message_ur, code).toBeTruthy();
    }
  });
});

describe("Mock_Backend transport", () => {
  it("throws naming the method and URL for an unknown route", async () => {
    const { transport, unhandled } = createMockTransport();
    await expect(transport(`${BASE}/no-such-route`, { method: "GET" })).rejects.toThrow(
      `Unhandled request: GET ${BASE}/no-such-route`,
    );
    expect(unhandled).toEqual([`GET ${BASE}/no-such-route`]);
  });

  it("throws for another host and sends nothing there", async () => {
    const { transport, state } = createMockTransport();
    await expect(transport("https://example.com/pages", { method: "GET" })).rejects.toThrow(
      "Unhandled request: GET https://example.com/pages",
    );
    expect(state.log).toEqual([]);
  });

  it("rejects with AbortError for an aborted signal", async () => {
    const { transport } = createMockTransport();
    const ctrl = new AbortController();
    ctrl.abort();
    await expect(transport(`${BASE}/balances`, { signal: ctrl.signal })).rejects.toMatchObject({ name: "AbortError" });
  });
});

describe("Mock_Backend handler", () => {
  it("derives the recorded row fields from its own state", () => {
    const state = createMockState();
    for (const row of fixtures.page.rows) {
      expect(refreshRow(structuredClone(row), state)).toEqual(row);
    }
  });

  it("answers list endpoints with the real shapes (bare arrays and Paginated, F1)", async () => {
    const { call } = setup();
    expect((await call("/customers")).body).toEqual(fixtures.customers);
    expect((await call("/entries")).body).toEqual(fixtures.entries);
    expect((await call("/balances")).body).toEqual(fixtures.balances);
    expect((await call("/summary?year=2025&month=11")).body).toEqual(fixtures.summary);
    expect((await call("/reminders/candidates")).body).toEqual(fixtures.reminderCandidates);
    expect((await call("/pages")).body).toEqual(fixtures.pages);
    const rows = await call(`/pages/${ids.page}/rows?limit=200`);
    expect(S.paginated(S.PageRow).parse(rows.body).items).toEqual(fixtures.page.rows);
    const reminders = await call("/reminders?status=approved");
    expect(S.paginated(S.Reminder).parse(reminders.body).items).toEqual([fixtures.reminderApproved]);
    expect((await call("/pages?limit=0")).body.error_code).toBe("INVALID_PAGINATION");
  });

  it("reproduces the recorded query answers", async () => {
    const { call } = setup();
    for (const [name, q] of Object.entries(fixtures.queries)) {
      const res = await call("/queries", json(q.request));
      expect(res.status, name).toBe(200);
      expect(res.body, name).toEqual(q.answer);
    }
  });

  it("reproduces the recorded draft text and share link", async () => {
    const { call } = setup();
    const draft = fixtures.reminderDraft;
    expect((await call(`/reminders/${draft.reminder_id}/discard`, { method: "POST" })).body.status).toBe("discarded");
    const again = await call(
      "/reminders/drafts",
      json({ customer_id: draft.customer_id, language: draft.language, shop_name: draft.shop_name }),
    );
    expect(again.status).toBe(201);
    expect(again.body.message_text).toBe(draft.message_text);
    expect(again.body.proof_filename).toBe(draft.proof_filename);
    const approved = fixtures.reminderApproved;
    expect(shareLink(approved.message_text, fixtures.reminderSettings[approved.customer_id].phone)).toBe(
      approved.share_link,
    );
  });

  it("serves PNG bytes for the image, crop and proof routes", async () => {
    const { call } = setup();
    const crop = fixtures.page.rows[0].crop_url;
    for (const path of [`/pages/${ids.page}/image`, crop, `/reminders/${ids.reminderDraft}/proof?download=true`]) {
      const res = await call(path);
      expect(res.status, path).toBe(200);
      expect(res.headers.get("Content-Type")).toBe("image/png");
      expect(new Uint8Array(res.body as ArrayBuffer)[1]).toBe(0x50);
    }
    const proof = await call(`/reminders/${ids.reminderDraft}/proof?download=true`);
    expect(proof.headers.get("Content-Disposition")).toMatch(/^attachment; filename="reminder-cust-sana-proof.png"/);
  });

  it("edit changes only the sent field and confirm creates an entry that moves the balance", async () => {
    const { call, state } = setup();
    const edit = await call(`/pages/${ids.page}/rows/${ids.rowLowAmount}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ amount_paisa: 125000 }),
    });
    const edited = S.RowEditResponse.parse(edit.body);
    expect(edited.fields.amount_paisa).toMatchObject({ current: 125000, ai: 120000, confidence: "high", edited: true });
    expect(edited.fields.item.edited).toBe(false);
    expect(edited.eligible_for_confirm_all).toBe(true);

    const before = state.entries.length;
    const confirmed = S.PageRow.parse((await call(`/pages/${ids.page}/rows/${ids.rowClean}/confirm`, { method: "POST" })).body);
    expect(confirmed).toMatchObject({ status: "confirmed", entry_status: "confirmed", match: null });
    expect(state.entries).toHaveLength(before + 1);
    const ali = (await call(`/balances/${ids.customerAli}`)).body;
    expect(ali.balance_paisa).toBe(100000 + 45000);

    const again = await call(`/pages/${ids.page}/rows/${ids.rowClean}/confirm`, { method: "POST" });
    expect(again.status).toBe(409);
    expect(again.body).toEqual(fixtures.errors.ROW_ALREADY_CONFIRMED.body);
    const incomplete = await call(`/pages/${ids.page}/rows/${ids.rowUnresolved}/confirm`, { method: "POST" });
    expect(incomplete.status).toBe(422);
    expect(incomplete.body).toMatchObject({ error_code: "ROW_INCOMPLETE", missing_fields: ["customer"] });
    expect(incomplete.body.message_ur).toContain("customer");
  });

  it("confirm-all needs the mismatch acknowledgement, then confirms eligible rows and lists skips", async () => {
    const { call } = setup();
    const refused = await call(`/pages/${ids.page}/confirm-all`, json({}));
    expect(refused.status).toBe(409);
    expect(refused.body).toEqual(fixtures.errors.TOTAL_MISMATCH_UNACKNOWLEDGED.body);
    const res = S.ConfirmAllResponse.parse((await call(`/pages/${ids.page}/confirm-all`, json({ acknowledge_total_mismatch: true }))).body);
    expect(res.confirmed).toEqual([ids.rowClean]);
    expect(res.skipped).toEqual([
      { row_id: ids.rowLowAmount, reason: "LOW_CONFIDENCE" },
      { row_id: ids.rowUnclear, reason: "UNCLEAR_FIELD" },
      { row_id: ids.rowUnresolved, reason: "CUSTOMER_UNRESOLVED" },
    ]);
  });

  it("customer action answers 200 for link and 201 for create_new (F5)", async () => {
    const path = `/pages/${ids.page}/rows/${ids.rowUnresolved}/customer`;
    const linked = await setup().call(path, json({ action: "link", customer_id: "cust-ahmed-khan", save_alias: false }));
    expect(linked.status).toBe(200);
    const body = S.CustomerActionResponse.parse(linked.body);
    expect(body.row.customer_link).toEqual({ customer_id: "cust-ahmed-khan", customer_name: "Ahmed Khan", link_status: "shopkeeper" });
    expect(body.row.eligible_for_confirm_all).toBe(true);
    const created = await setup().call(path, json({ action: "create_new" }));
    expect(created.status).toBe(201);
    expect(S.CustomerActionResponse.parse(created.body)).toMatchObject({ customer_created: true });
  });

  it("drafts, edits and approves a reminder with a share object", async () => {
    const { call } = setup();
    const draft = S.Reminder.parse(
      (await call("/reminders/drafts", json({ customer_id: ids.customerAli, language: "roman_urdu", shop_name: null }))).body,
    );
    expect(draft).toMatchObject({ status: "draft", share: { share_link: null, share_text: null, proof_content_type: "image/png" } });
    const dup = await call("/reminders/drafts", json({ customer_id: ids.customerAli, language: "roman_urdu" }));
    expect(dup.body).toMatchObject({ error_code: "DRAFT_ALREADY_OPEN", reminder_id: draft.reminder_id });
    const edited = await call(`/reminders/${draft.reminder_id}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ message_text: "Ali bhai, Rs. 1,000 baqi hain." }),
    });
    expect(edited.body.message_text).toBe("Ali bhai, Rs. 1,000 baqi hain.");
    const approved = S.Reminder.parse((await call(`/reminders/${draft.reminder_id}/approve`, { method: "POST" })).body);
    expect(approved).toMatchObject({ status: "approved", delivery: "manual_share" });
    expect(approved.share.share_text).toBe("Ali bhai, Rs. 1,000 baqi hain.");
    expect(approved.share.share_link).toBe("https://wa.me/923004445566?text=Ali%20bhai%2C%20Rs.%201%2C000%20baqi%20hain.");
    const again = await call(`/reminders/${draft.reminder_id}/approve`, { method: "POST" });
    expect(again.body).toEqual(fixtures.errors.REMINDER_NOT_DRAFT.body);
  });

  it("returns the real error bodies, including ledger-core bodies without message_ur", async () => {
    const { call } = setup();
    const missing = await call("/balances/nobody");
    expect(missing).toMatchObject({ status: 404, body: { error_code: "CUSTOMER_NOT_FOUND", message: "Customer not found" } });
    expect(missing.body.message_ur).toBeUndefined();
    const audio = await call("/queries", { method: "POST", headers: { "Content-Type": "audio/webm" }, body: "x" });
    expect(audio.status).toBe(415);
    expect(audio.body).toEqual(fixtures.errors.UNSUPPORTED_MEDIA_TYPE.body);
  });

  it("uploads a page from multipart and returns queued responses once", async () => {
    const { call, state } = setup();
    state.queued.push({ method: "POST", path: "/pages", response: errorResponse("READER_BUSY") });
    const form = () => {
      const f = new FormData();
      f.append("file", new File([pngBytes("page_image")], "page.png", { type: "image/png" }));
      return f;
    };
    const busy = await call("/pages", { method: "POST", body: form() });
    expect(busy.status).toBe(503);
    expect(busy.body).toMatchObject({ error_code: "READER_BUSY", page_id: ids.page, retry_after_seconds: 60 });
    expect(busy.headers.get("Retry-After")).toBe("60");
    const page = await call("/pages", { method: "POST", body: form() });
    expect(page.status).toBe(201);
    expect(S.PageWithRows.parse(page.body).rows).toHaveLength(4);
    const empty = await call("/pages", { method: "POST", body: new FormData() });
    expect(empty.body.error_code).toBe("MISSING_REQUIRED_FIELD");
  });
});
