/**
 * One call per Backend endpoint through the typed endpoint modules and the
 * real ApiClient, answered by the Mock_Backend transport. Each call returns
 * data that passed its zod schema inside the client; `unhandled` must stay
 * empty so a wrong URL cannot hide behind NETWORK_ERROR.
 */
import { afterEach, beforeEach, describe, expect, it } from "vitest";
import { audit, balances, customers, entries, imports, pages, queries, reminders, rows, summary } from "../../src/api/endpoints";
import { ApiError } from "../../src/api/errors";
import { apiClient, setTransportProvider } from "../../src/api/registry";
import { apiBaseUrl } from "../../src/config/env";
import { fixtures, ids } from "../mock-backend/fixtures";
import { createMockTransport, type MockTransport } from "../mock-backend/transport";

let mock: MockTransport;

beforeEach(() => {
  mock = createMockTransport({ baseUrl: apiBaseUrl() });
  setTransportProvider(() => mock.transport);
});

afterEach(() => {
  expect(mock.unhandled).toEqual([]);
  setTransportProvider(null);
});

const png = () => new File([new Uint8Array([137, 80, 78, 71])], "page.png", { type: "image/png" });

/** Path and method of every request the mock received. */
const sent = () => mock.state.log.map((r) => `${r.method} ${r.path}`);

describe("pages endpoints", () => {
  it("POST /pages uploads multipart and returns the page with rows", async () => {
    const page = await pages.uploadPage({ file: png(), year: "2025", pageNumber: "3" });
    expect(page.page_id).toBe(ids.page);
    expect(page.rows).toHaveLength(4);
    const req = mock.state.log[0];
    expect(req.bodyKind).toBe("form");
    expect(Object.keys(req.body as object).sort()).toEqual(["file", "page_number", "year"]);
  });

  it("GET /pages, GET /pages/{id}, POST /pages/{id}/read, GET /pages/{id}/image", async () => {
    const list = await pages.listPages({ limit: 50, offset: 0 });
    expect(list.items.length).toBeGreaterThan(0);
    expect(list).toMatchObject({ limit: 50, offset: 0 });
    expect((await pages.getPage(ids.page)).page_id).toBe(ids.page);
    expect((await pages.readPage(ids.page)).rows).toHaveLength(4);
    const image = await apiClient().blob(pages.pageImagePath(ids.page));
    expect(image.type).toBe("image/png");
    expect(sent()).toEqual([
      "GET /pages",
      `GET /pages/${ids.page}`,
      `POST /pages/${ids.page}/read`,
      `GET /pages/${ids.page}/image`,
    ]);
  });
});

describe("rows endpoints", () => {
  it("lists, reads, edits, confirms, rejects and restores rows", async () => {
    const list = await rows.listRows(ids.page, { limit: 200, offset: 0 });
    expect(list.total).toBe(4);
    expect((await rows.loadAllRows(ids.page)).items.map((r) => r.row_id)).toEqual(list.items.map((r) => r.row_id));
    expect((await rows.getRow(ids.page, ids.rowClean)).row_id).toBe(ids.rowClean);

    const edited = await rows.patchRow(ids.page, ids.rowLowAmount, { amount_paisa: 150050 });
    expect(edited.fields.amount_paisa.current).toBe(150050);
    expect(edited.notices).toEqual([]);

    expect((await rows.confirmRow(ids.page, ids.rowClean)).status).toBe("confirmed");
    expect((await rows.rejectRow(ids.page, ids.rowLowAmount)).status).toBe("rejected");
    expect((await rows.restoreRow(ids.page, ids.rowLowAmount)).status).toBe("proposed");
  });

  it("customer matches, crop image and confirm-all", async () => {
    const matches = await rows.getRowMatches(ids.page, ids.rowUnresolved);
    expect(matches.candidates.length).toBeGreaterThanOrEqual(2);
    const crop = await apiClient().blob(rows.cropPath(ids.page, ids.rowClean));
    expect(crop.type).toBe("image/png");
    const result = await rows.confirmAll(ids.page, { acknowledge_total_mismatch: true });
    expect(result.confirmed_count + result.skipped_count).toBeGreaterThan(0);
    expect(result.confirmed_count).toBe(result.confirmed.length);
  });

  it("the customer action accepts 200 for link and 201 for create_new (F5)", async () => {
    const matches = await rows.getRowMatches(ids.page, ids.rowUnresolved);
    const linked = await rows.customerAction(ids.page, ids.rowUnresolved, {
      action: "link",
      customer_id: matches.candidates[0].customer_id,
      save_alias: false,
    });
    expect(linked.customer_created).toBe(false);
    expect(linked.row.customer_link.link_status).toBe("shopkeeper");

    const created = await rows.customerAction(ids.page, ids.rowUnclear, {
      action: "create_new",
      name: "Nadia Bibi",
      save_alias: false,
    });
    expect(created.customer_created).toBe(true);
    expect(created.row.customer_link.customer_name).toBe("Nadia Bibi");
  });
});

describe("imports and audit report endpoints", () => {
  it("POST /imports, GET /imports/{id}, resume, regenerate reports, page audit report", async () => {
    const created = await imports.createImport({ files: [png(), png()], year: "2024" });
    expect(created.import_id).toBe(ids.importId);
    const form = mock.state.log[0].body as Record<string, unknown[]>;
    expect(form.files).toHaveLength(2);

    expect((await imports.getImport(ids.importId)).import_id).toBe(ids.importId);
    expect((await imports.resumeImport(ids.importId)).import_id).toBe(ids.importId);
    const regenerated = await imports.regenerateAuditReports(ids.importId, "2025-11-20");
    expect(regenerated.reference_date).toBe("2025-11-20");
    expect(regenerated.reports.length).toBeGreaterThan(0);
    expect((await imports.getPageAuditReport(ids.auditReportPage)).page_id).toBe(ids.auditReportPage);
  });
});

describe("customer, balance, entry, summary and audit endpoints", () => {
  it("customers: list, create, get, rename, name match", async () => {
    const list = await customers.listCustomers();
    expect(list.length).toBe(fixtures.customers.filter((c) => !c.deleted).length);
    const created = await customers.createCustomer("Zainab");
    expect(created.name).toBe("Zainab");
    expect((await customers.getCustomer(ids.customerAli)).id).toBe(ids.customerAli);
    expect((await customers.renameCustomer(created.id, "Zainab Khan")).name).toBe("Zainab Khan");
    const match = await customers.matchCustomerName("Ali");
    expect(match.candidates.some((c) => c.customer_id === ids.customerAli)).toBe(true);
    expect(mock.state.log.at(-1)?.query).toEqual({ name: "Ali" });
  });

  it("bare-array lists send no limit or offset (F1)", async () => {
    const all = await balances.listBalances();
    expect(all.map((b) => b.customer_id)).toContain(ids.customerAdvance);
    expect((await balances.getBalance(ids.customerAli)).customer_id).toBe(ids.customerAli);
    const list = await entries.listEntries({ customerId: ids.customerAli, status: "confirmed" });
    expect(list.every((e) => e.customer_id === ids.customerAli && Number.isSafeInteger(e.amount_paisa))).toBe(true);
    for (const req of mock.state.log) {
      expect(req.query).not.toHaveProperty("limit");
      expect(req.query).not.toHaveProperty("offset");
    }
  });

  it("GET /summary, GET /entries/{id}/audit, GET /customers/{id}/audit", async () => {
    const month = await summary.getSummary({ year: 2025, month: 11 });
    expect(month).toMatchObject({ year: 2025, month: 11, customer_id: null });
    expect(mock.state.log[0].query).toEqual({ year: "2025", month: "11" });
    const entryId = fixtures.entries[0].id;
    expect(Array.isArray(await audit.getEntryAudit(entryId))).toBe(true);
    expect(Array.isArray(await audit.getCustomerAudit(fixtures.entries[0].customer_id))).toBe(true);
  });
});

describe("reminders endpoints", () => {
  it("candidates, drafts, list, get, edit, approve, discard, proof", async () => {
    const candidates = await reminders.listCandidates({ limit: 50, offset: 0 });
    const free = candidates.items.find((c) => c.open_draft_id === null);
    expect(free).toBeDefined();

    const draft = await reminders.createDraft({ customer_id: free!.customer_id, language: "roman_urdu", include_proof_note: true });
    expect(draft.status).toBe("draft");
    expect((await reminders.listReminders({ status: "draft" })).items.map((r) => r.reminder_id)).toContain(draft.reminder_id);
    expect((await reminders.getReminder(ids.reminderDraft)).status).toBe("draft");

    const edited = await reminders.editReminder(ids.reminderDraft, "Assalam o alaikum, please pay.");
    expect(edited.message_text).toBe("Assalam o alaikum, please pay.");
    const approved = await reminders.approveReminder(ids.reminderDraft);
    expect(approved.status).toBe("approved");
    expect(approved.share.share_text).toBe("Assalam o alaikum, please pay.");
    expect((await reminders.discardReminder(draft.reminder_id)).status).toBe("discarded");

    const proof = await reminders.getProofBlob(ids.reminderApproved, true);
    expect(proof.type).toBe("image/png");
    expect(mock.state.log.at(-1)?.query).toEqual({ download: "true" });
  });

  it("GET and PUT reminder settings", async () => {
    const before = await reminders.getReminderSettings(ids.customerAli);
    expect(before.customer_id).toBe(ids.customerAli);
    const after = await reminders.putReminderSettings(ids.customerAli, { do_not_remind: true });
    expect(after.do_not_remind).toBe(true);
  });
});

describe("queries endpoint", () => {
  it("POST /queries answers with the QueryAnswer shape", async () => {
    const { request } = fixtures.queries.total_outstanding;
    const answer = await queries.askQuestion(request);
    expect(answer.intent.kind).toBe("total_outstanding");
    expect(Number.isSafeInteger(answer.total_outstanding_paisa)).toBe(true);
  });
});

describe("errors through endpoints", () => {
  it("a Backend error code reaches the caller as an ApiError", async () => {
    const error = await pages.getPage("page-missing").catch((e: unknown) => e);
    expect(error).toBeInstanceOf(ApiError);
    expect((error as ApiError).error_code).toBe("PAGE_NOT_FOUND");
    expect((error as ApiError).http_status).toBe(404);
  });
});
