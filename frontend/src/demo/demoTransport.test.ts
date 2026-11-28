import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { isApiError, type ApiError } from "../api/errors";
import { audit, balances, customers, entries, imports, pages, reminders, rows, summary } from "../api/endpoints";
import { setTransportProvider } from "../api/registry";
import { DEFAULT_API_URL } from "../config/env";
import rawFixture from "./fixtures/demo-fixture.json";
import { DEMO_ASSET_URLS } from "./assetUrls";
import { createDemoStore, type DemoStore } from "./demoStore";
import { createDemoTransport, demoAssetBytes, demoImageResolver } from "./demoTransport";
import { validateFixture, type DemoFixture } from "./validateFixture";

// Requirements 20.5, 20.6, 20.9, 20.20.

function fixture(): DemoFixture {
  const result = validateFixture(rawFixture);
  if (!result.ok) throw new Error(result.problems.join("\n"));
  return result.fixture;
}

const fx = fixture();
const PAGE = fx.page.page_id;
const byName = (name: string) => fx.customers.find((c) => c.name === name)!.id;
const HAMZA = byName("Hamza");
const rowAt = (line: number) => fx.rows.find((r) => r.line_number === line)!.row_id;

let store: DemoStore;
let fetchSpy: ReturnType<typeof vi.fn>;

beforeEach(() => {
  store = createDemoStore(fx);
  const transport = createDemoTransport(store, fx, { baseUrl: DEFAULT_API_URL });
  setTransportProvider(() => transport);
  fetchSpy = vi.fn(() => {
    throw new Error("network used");
  });
  globalThis.fetch = fetchSpy as unknown as typeof fetch;
});

afterEach(() => {
  setTransportProvider(null);
  expect(fetchSpy).not.toHaveBeenCalled();
});

async function apiError(p: Promise<unknown>): Promise<ApiError> {
  try {
    await p;
  } catch (e) {
    if (isApiError(e)) return e;
    throw e;
  }
  throw new Error("expected an ApiError");
}

describe("demoTransport reads", () => {
  it("answers every read endpoint the screens use with data that parses", async () => {
    expect((await pages.listPages({ status: "ready_for_review" })).items.map((p) => p.page_id)).toEqual([PAGE]);
    expect((await pages.getPage(PAGE)).page_id).toBe(PAGE);
    const all = await rows.loadAllRows(PAGE);
    expect(all.items.map((r) => r.line_number)).toEqual([1, 2, 3, 4, 5, 6]);
    expect((await rows.getRow(PAGE, rowAt(2))).row_id).toBe(rowAt(2));
    expect((await rows.getRowMatches(PAGE, rowAt(1))).status).toBe("exact");
    expect((await customers.matchCustomerName("Hamza")).candidates[0].customer_id).toBe(HAMZA);
    expect((await customers.listCustomers()).length).toBe(3);
    expect((await customers.getCustomer(HAMZA)).name).toBe("Hamza");
    expect(await audit.getCustomerAudit(HAMZA)).toEqual([]);
    expect(await audit.getEntryAudit(fx.entries[0].id)).toEqual([]);
    expect((await balances.listBalances()).map((b) => b.customer_id)).toEqual(fx.balances.map((b) => b.customer_id));
    expect((await balances.getBalance(HAMZA)).balance_paisa).toBe(45_000);
    const confirmed = await entries.listEntries({ customerId: HAMZA, status: "confirmed" });
    expect(confirmed.every((e) => e.customer_id === HAMZA && e.status === "confirmed")).toBe(true);
    expect((await summary.getSummary({ year: fx.summary.year, month: fx.summary.month })).year).toBe(2026);
    expect((await reminders.listCandidates()).items.map((c) => c.customer_name)).toEqual(["Hamza", "Imran"]);
    expect((await reminders.getReminderSettings(HAMZA)).phone).toBe("920000000");
    expect((await reminders.listReminders({ status: "draft" })).total).toBe(0);
  });

  it("serves bundled PNG bytes for proof images, with the file name", async () => {
    const draft = await reminders.createDraft({ customer_id: HAMZA, language: "urdu", include_proof_note: true });
    const blob = await reminders.getProofBlob(draft.reminder_id, true);
    expect(blob.type).toBe("image/png");
    const bytes = new Uint8Array(await blob.arrayBuffer());
    expect(Array.from(bytes.slice(1, 4))).toEqual([0x50, 0x4e, 0x47]); // "PNG"
    expect(demoAssetBytes(fx.assets.proof)?.length).toBe(bytes.length);
  });

  it("maps Backend image paths to bundled assets", () => {
    const resolve = demoImageResolver(store, fx);
    expect(resolve(`/pages/${PAGE}/image`)).toBe(DEMO_ASSET_URLS[fx.assets.page_photo]);
    expect(resolve(`/pages/${PAGE}/rows/${rowAt(3)}/crop`)).toBe(DEMO_ASSET_URLS[fx.assets.crops[rowAt(3)]]);
    expect(resolve("/pages/other/image")).toBe("data:,");
  });
});

describe("demoTransport writes", () => {
  it("runs link, edit, confirm, reject, restore and confirm-all in the Demo_Store", async () => {
    const linked = await rows.customerAction(PAGE, rowAt(1), { action: "link", customer_id: HAMZA, save_alias: false });
    expect(linked.row.customer_link.link_status).toBe("shopkeeper");
    const edited = await rows.patchRow(PAGE, rowAt(1), { date: "2026-09-01" });
    expect(edited.fields.date.current).toBe("2026-09-01");
    expect(edited.notices).toEqual([]);
    expect((await rows.confirmRow(PAGE, rowAt(1))).status).toBe("confirmed");
    expect((await rows.rejectRow(PAGE, rowAt(2))).status).toBe("rejected");
    expect((await rows.restoreRow(PAGE, rowAt(2))).status).toBe("proposed");
    const all = await rows.confirmAll(PAGE);
    expect(all.confirmed_count + all.skipped_count).toBe(5);
    expect((await balances.getBalance(HAMZA)).balance_paisa).toBe(45_000 + 145_000);
  });

  it("runs the reminder draft, edit and approve flow", async () => {
    const draft = await reminders.createDraft({ customer_id: HAMZA, language: "urdu", include_proof_note: true });
    expect(draft.status).toBe("draft");
    const edited = await reminders.editReminder(draft.reminder_id, "Salam");
    expect(edited.message_text).toBe("Salam");
    const approved = await reminders.approveReminder(draft.reminder_id);
    expect(approved.status).toBe("approved");
    expect(approved.share.share_text).toBe("Salam");
    expect(approved.share.share_link?.startsWith("https://wa.me/920000000?text=")).toBe(true);
  });

  it("adds and renames customers and saves reminder settings", async () => {
    const added = await customers.createCustomer("Zainab");
    expect((await customers.renameCustomer(added.id, "Zainab Bibi")).name).toBe("Zainab Bibi");
    expect((await customers.listCustomers()).map((c) => c.name)).toContain("Zainab Bibi");
    const saved = await reminders.putReminderSettings(HAMZA, { do_not_remind: false, phone: "0300 1234567" });
    expect(saved.phone).toBe("923001234567");
  });
});

describe("demoTransport errors", () => {
  it("returns Backend-shaped errors with the recorded text", async () => {
    const incomplete = await apiError(rows.confirmRow(PAGE, rowAt(1)));
    expect(incomplete.error_code).toBe("ROW_INCOMPLETE");
    expect(incomplete.http_status).toBe(422);
    // The Backend's recorded missing fields: with the page year given, only the customer.
    const line1 = fx.rows.find((r) => r.line_number === 1)!;
    const recordedMissing = line1.missing_fields;
    expect(recordedMissing).toContain("customer");
    if (line1.fields.date.current !== null) expect(recordedMissing).toEqual(["customer"]);
    expect(incomplete.missing_fields).toEqual(recordedMissing);
    expect(incomplete.message).toBe(fx.errors.ROW_INCOMPLETE.body.message);

    const badDate = await apiError(rows.patchRow(PAGE, rowAt(1), { date: "kal" }));
    expect(badDate.error_code).toBe("INVALID_DATE_FORMAT");
    expect(badDate.message_ur).toBe(fx.errors.INVALID_DATE_FORMAT.body.message_ur);

    const phone = await apiError(reminders.putReminderSettings(HAMZA, { do_not_remind: false, phone: "12" }));
    expect(phone.error_code).toBe("INVALID_PHONE");
    expect(phone.message.length).toBeGreaterThan(0);

    expect((await apiError(pages.getPage("nope"))).error_code).toBe("PAGE_NOT_FOUND");
    expect((await apiError(pages.listPages({ limit: 500 }))).error_code).toBe("INVALID_PAGINATION");
    const report = await apiError(imports.getPageAuditReport(PAGE));
    expect([report.error_code, report.http_status, report.page_id]).toEqual(["REPORT_NOT_AVAILABLE", 409, PAGE]);
  });

  it("rejects routes it does not handle and other hosts, without any network call", async () => {
    const transport = createDemoTransport(store, fx, { baseUrl: DEFAULT_API_URL });
    await expect(transport(`${DEFAULT_API_URL}/queries`, { method: "POST", body: "{}" })).rejects.toThrow(
      "Unhandled demo request: POST",
    );
    await expect(transport("https://example.com/pages", { method: "GET" })).rejects.toThrow("Unhandled demo request");
    await expect(transport(`${DEFAULT_API_URL}/nothing`, { method: "GET" })).rejects.toThrow("Unhandled demo request");
  });
});


// Bug condition exploration (demo-fixture-year-fix, Property 1).
// **Validates: Requirements 2.4, 2.7**
describe("Bug condition: demoTransport serves the 2026 recording", () => {
  it("the recorded summary month is in 2026", async () => {
    const s = await summary.getSummary({ year: fx.summary.year, month: fx.summary.month });
    expect(s.year).toBe(2026);
  });

  it("confirming unlinked line 1 is refused with only the customer missing", async () => {
    const incomplete = await apiError(rows.confirmRow(PAGE, rowAt(1)));
    expect(incomplete.error_code).toBe("ROW_INCOMPLETE");
    expect(incomplete.missing_fields).toEqual(["customer"]);
  });
});
