import { describe, expect, it } from "vitest";
import type { CustomerActionResponse, PageRow, Reminder, RowEditResponse } from "../api/schemas";
import rawFixture from "./fixtures/demo-fixture.json";
import {
  createDemoStore,
  initialDemoState,
  reduceDemo,
  selectBalance,
  selectBalances,
  selectCandidates,
  selectCustomerMatches,
  selectPageWithRows,
  selectRow,
  selectSummary,
  type DemoAction,
  type DemoOutcome,
  type DemoStore,
} from "./demoStore";
import { validateFixture, type DemoFixture } from "./validateFixture";

// Requirements 20.9, 20.10, 20.20.

function fixture(): DemoFixture {
  const result = validateFixture(rawFixture);
  if (!result.ok) throw new Error(result.problems.join("\n"));
  return result.fixture;
}

const fx = fixture();
const byName = (name: string) => fx.customers.find((c) => c.name === name)!.id;
const HAMZA = byName("Hamza");
const AYESHA = byName("Ayesha");
const IMRAN = byName("Imran");
const rowAt = (line: number) => fx.rows.find((r) => r.line_number === line)!.row_id;
// The Backend's own `missing_fields` for a recorded row. With the page year given,
// dates resolve and only the unresolved customer may be missing.
const recordedMissing = (line: number) => fx.rows.find((r) => r.line_number === line)!.missing_fields;
const skipReason = (line: number) =>
  recordedMissing(line).some((m) => m !== "customer") ? "ROW_INCOMPLETE" : "CUSTOMER_UNRESOLVED";

function ok<T>(outcome: DemoOutcome): T {
  if (!outcome.ok) throw new Error(`expected success, got ${outcome.error.error_code}`);
  return outcome.body as T;
}

function code(outcome: DemoOutcome): string {
  if (outcome.ok) throw new Error("expected an error");
  return outcome.error.error_code;
}

function makeComplete(store: DemoStore, line: number, customerId: string, date = "2026-10-02"): void {
  ok(store.dispatch({ type: "patchRow", rowId: rowAt(line), patch: { date } }));
  ok(store.dispatch({ type: "linkCustomer", rowId: rowAt(line), customerId }));
}

describe("Demo_Store initial views equal the recorded Backend responses", () => {
  const state = initialDemoState(fx);

  it("page, rows and customer matches", () => {
    expect(selectPageWithRows(state)).toEqual(fx.page);
    for (const row of fx.rows) {
      expect(selectRow(state, row.row_id)).toEqual(row);
      expect(selectCustomerMatches(state, row.row_id)).toEqual(fx.customer_matches[row.row_id]);
    }
  });

  it("balances, monthly summary and reminder candidates", () => {
    expect(selectBalances(state)).toEqual(fx.balances);
    expect(selectSummary(state, fx.summary.year, fx.summary.month)).toEqual(fx.summary);
    expect(selectCandidates(state)).toEqual(fx.reminder_candidates.items);
  });

  it("a draft and approve for the recorded customer reproduce the recorded reminders", () => {
    const store = createDemoStore(fx);
    const draft = ok<Reminder>(store.dispatch({ type: "draftReminder", body: { customer_id: HAMZA, language: "urdu" } }));
    expect(draft).toEqual(fx.reminder_draft);
    expect(selectCandidates(store.getState())[0].open_draft_id).toBe(draft.reminder_id);
    const approved = ok<Reminder>(store.dispatch({ type: "approveReminder", reminderId: draft.reminder_id }));
    expect(approved).toEqual(fx.reminder_approved);
    expect(selectCandidates(store.getState())[0].last_approved_at).toBe(fx.reminder_approved.approved_at);
  });
});

describe("Demo_Store row actions", () => {
  it("refuses an incomplete confirm with the missing fields and changes nothing", () => {
    const store = createDemoStore(fx);
    const before = store.getState();
    const outcome = store.dispatch({ type: "confirmRow", rowId: rowAt(1) });
    expect(recordedMissing(1)).toContain("customer");
    expect(outcome).toEqual({
      ok: false,
      error: { error_code: "ROW_INCOMPLETE", status: 422, detail: { missing_fields: recordedMissing(1) } },
    });
    expect(store.getState()).toBe(before);
  });

  it("confirm creates one entry and the balance is the sum of entries", () => {
    const store = createDemoStore(fx);
    makeComplete(store, 1, HAMZA);
    const row = ok<PageRow>(store.dispatch({ type: "confirmRow", rowId: rowAt(1) }));
    expect(row.status).toBe("confirmed");
    expect(row.entry_status).toBe("confirmed");
    const entry = store.getState().entries.find((e) => e.id === row.entry_id)!;
    expect(entry).toMatchObject({
      customer_id: HAMZA,
      amount_paisa: 145000,
      entry_type: "udhaar",
      entry_date: "2026-10-02",
      source: `page:${fx.page.page_id}:row1`,
      notes: "rice 5kg",
      status: "confirmed",
    });
    expect(selectBalance(store.getState(), HAMZA)).toMatchObject({
      balance_paisa: 45000 + 145000,
      oldest_unpaid_date: fx.balances.find((b) => b.customer_id === HAMZA)!.oldest_unpaid_date,
    });
    expect(selectSummary(store.getState(), 2026, 10)).toMatchObject({
      udhaar_total_paisa: 145000,
      jama_total_paisa: 0,
      total_outstanding_paisa: fx.summary.total_outstanding_paisa + 145000,
    });
    expect(selectPageWithRows(store.getState()).row_counts).toEqual({ proposed: 5, confirmed: 1, rejected: 0 });
    expect(code(store.dispatch({ type: "confirmRow", rowId: rowAt(1) }))).toBe("ROW_ALREADY_CONFIRMED");
  });

  it("lists a same-key entry as a duplicate but confirms it, as the Backend does for another source", () => {
    const store = createDemoStore(fx);
    const recorded = fx.entries.find((e) => e.customer_id === HAMZA && e.entry_type === "udhaar")!;
    makeComplete(store, 1, HAMZA, recorded.entry_date);
    expect(selectRow(store.getState(), rowAt(1))!.duplicate_of_entry_ids).toEqual([recorded.id]);
    expect(store.dispatch({ type: "confirmRow", rowId: rowAt(1) }).ok).toBe(true);
  });

  it("validates edits like the Backend and marks an edited field", () => {
    const store = createDemoStore(fx);
    const id = rowAt(1);
    const patch = (p: unknown) => store.dispatch({ type: "patchRow", rowId: id, patch: p });
    expect(code(patch({ amount_paisa: 12.5 }))).toBe("FLOAT_MONEY_VALUE");
    expect(code(patch({ amount_paisa: 0 }))).toBe("INVALID_AMOUNT");
    expect(code(patch({ amount_paisa: "100" }))).toBe("INVALID_AMOUNT");
    expect(code(patch({ date: "01/09" }))).toBe("INVALID_DATE_FORMAT");
    expect(code(patch({ date: "2025-02-30" }))).toBe("INVALID_DATE_FORMAT");
    expect(code(patch({ type: "credit" }))).toBe("INVALID_ENTRY_TYPE");
    expect(code(patch({}))).toBe("NO_FIELDS_TO_UPDATE");
    expect(code(patch({ colour: "red" }))).toBe("VALIDATION_ERROR");
    const edited = ok<RowEditResponse>(patch({ date: " 2025-09-04 ", amount_paisa: 150000 }));
    expect(edited.notices).toEqual([]);
    expect(edited.fields.date).toMatchObject({ current: "2025-09-04", confidence: "high", unclear: false, edited: true });
    expect(edited.fields.amount_paisa).toMatchObject({ current: 150000, ai: 145000, edited: true });
    expect(edited.missing_fields).toEqual(["customer"]);
  });

  it("a customer edit re-matches and links only on an exact match", () => {
    const store = createDemoStore(fx);
    const id = rowAt(2);
    const exact = ok<RowEditResponse>(store.dispatch({ type: "patchRow", rowId: id, patch: { customer: "  imran " } }));
    expect(exact.customer_link).toEqual({ customer_id: IMRAN, customer_name: "Imran", link_status: "auto_exact" });
    const none = ok<RowEditResponse>(store.dispatch({ type: "patchRow", rowId: id, patch: { customer: "Zainab" } }));
    expect(none.customer_link.link_status).toBe("unresolved");
    expect(none.match).toEqual({
      status: "none",
      candidates: [],
      suggestion: { suggestion: "new_customer", proposed_name: "Zainab" },
    });
    const created = store.dispatch({ type: "createCustomer", rowId: id });
    expect(created.ok && created.status).toBe(201);
    const body = ok<CustomerActionResponse>(created);
    expect(body).toMatchObject({ customer_created: true, alias_saved: false });
    expect(body.row.customer_link).toMatchObject({ customer_name: "Zainab", link_status: "shopkeeper" });
    expect(selectBalance(store.getState(), body.customer_id)).toMatchObject({ balance_paisa: 0, oldest_unpaid_date: null });
  });

  it("link saves an alias only when asked and not redundant", () => {
    const store = createDemoStore(fx);
    const linked = ok<CustomerActionResponse>(
      store.dispatch({ type: "linkCustomer", rowId: rowAt(1), customerId: AYESHA, saveAlias: true }),
    );
    expect(linked.alias_saved).toBe(true);
    // "Hamza" is now an alias of Ayesha as well as Hamza's name: two exact matches.
    expect(selectCustomerMatches(store.getState(), rowAt(3))!.status).toBe("ambiguous");
    expect(code(store.dispatch({ type: "linkCustomer", rowId: rowAt(1), customerId: "nobody" }))).toBe("CUSTOMER_NOT_FOUND");
  });

  it("reject and restore follow the row state machine", () => {
    const store = createDemoStore(fx);
    const id = rowAt(4);
    expect(code(store.dispatch({ type: "restoreRow", rowId: id }))).toBe("ROW_NOT_REJECTED");
    expect(ok<PageRow>(store.dispatch({ type: "rejectRow", rowId: id })).status).toBe("rejected");
    expect(code(store.dispatch({ type: "rejectRow", rowId: id }))).toBe("ROW_ALREADY_REJECTED");
    expect(code(store.dispatch({ type: "patchRow", rowId: id, patch: { item: "x" } }))).toBe("ROW_ALREADY_REJECTED");
    expect(ok<PageRow>(store.dispatch({ type: "restoreRow", rowId: id })).status).toBe("proposed");
    expect(code(store.dispatch({ type: "rejectRow", rowId: "missing" }))).toBe("ROW_NOT_FOUND");
  });

  it("confirm-all confirms eligible rows and skips the others with their reasons", () => {
    const store = createDemoStore(fx);
    ok(store.dispatch({ type: "patchRow", rowId: rowAt(2), patch: { date: "2026-10-03" } }));
    makeComplete(store, 4, IMRAN, "2026-10-04");
    const res = store.dispatch({ type: "confirmAll" });
    expect(ok(res)).toEqual({
      confirmed: [rowAt(4)],
      skipped: [
        { row_id: rowAt(1), reason: skipReason(1) },
        { row_id: rowAt(2), reason: "CUSTOMER_UNRESOLVED" },
        { row_id: rowAt(3), reason: skipReason(3) },
        { row_id: rowAt(5), reason: skipReason(5) },
        { row_id: rowAt(6), reason: skipReason(6) },
      ],
      confirmed_count: 1,
      skipped_count: 5,
    });
    expect(selectBalance(store.getState(), IMRAN)!.balance_paisa).toBe(128000 + 56000);
  });
});

describe("Demo_Store reminder actions", () => {
  it("refuses drafts the Backend refuses", () => {
    const store = createDemoStore(fx);
    expect(code(store.dispatch({ type: "draftReminder", body: { customer_id: AYESHA, language: "urdu" } }))).toBe(
      "NO_BALANCE_DUE",
    );
    expect(code(store.dispatch({ type: "draftReminder", body: { customer_id: HAMZA, language: "english" } }))).toBe(
      "INVALID_LANGUAGE",
    );
    expect(code(store.dispatch({ type: "draftReminder", body: { language: "urdu" } }))).toBe("INVALID_REQUEST");
    expect(
      code(store.dispatch({ type: "draftReminder", body: { customer_id: HAMZA, language: "urdu", amount_paisa: 1.5 } })),
    ).toBe("VALIDATION_ERROR");
    const draft = ok<Reminder>(store.dispatch({ type: "draftReminder", body: { customer_id: HAMZA, language: "urdu" } }));
    const again = store.dispatch({ type: "draftReminder", body: { customer_id: HAMZA, language: "urdu" } });
    expect(again).toEqual({
      ok: false,
      error: { error_code: "DRAFT_ALREADY_OPEN", status: 409, detail: { reminder_id: draft.reminder_id } },
    });
  });

  it("edit keeps the text as typed, approve uses it, then the reminder is no longer a draft", () => {
    const store = createDemoStore(fx);
    const draft = ok<Reminder>(
      store.dispatch({ type: "draftReminder", body: { customer_id: IMRAN, language: "roman_urdu", shop_name: " Ali Store " } }),
    );
    expect(draft.reminder_id).not.toBe(fx.reminder_draft.reminder_id);
    const imran = fx.balances.find((b) => b.customer_id === IMRAN)!;
    expect(draft).toMatchObject({
      balance_paisa: 128000,
      oldest_unpaid_date: imran.oldest_unpaid_date,
      days_overdue: imran.days_overdue,
      direction: "ltr",
    });
    expect(draft.message_text).toContain("Rs. 1,280");
    expect(draft.message_text.endsWith("\nAli Store")).toBe(true);
    expect(code(store.dispatch({ type: "editReminder", reminderId: draft.reminder_id, messageText: "   " }))).toBe(
      "MESSAGE_TEXT_INVALID",
    );
    const edited = ok<Reminder>(
      store.dispatch({ type: "editReminder", reminderId: draft.reminder_id, messageText: " Hello Imran " }),
    );
    expect(edited.message_text).toBe(" Hello Imran ");
    const approved = ok<Reminder>(store.dispatch({ type: "approveReminder", reminderId: draft.reminder_id }));
    expect(approved.share.share_text).toBe(" Hello Imran ");
    expect(approved.share_link).toBe(`https://wa.me/${fx.reminder_settings[IMRAN].phone}?text=%20Hello%20Imran%20`);
    expect(approved.delivery).toBe("manual_share");
    expect(code(store.dispatch({ type: "editReminder", reminderId: draft.reminder_id, messageText: "x" }))).toBe(
      "REMINDER_NOT_DRAFT",
    );
    expect(code(store.dispatch({ type: "approveReminder", reminderId: "missing" }))).toBe("REMINDER_NOT_FOUND");
  });

  it("approve is refused as stale when the balance changed, and discard closes the draft", () => {
    const store = createDemoStore(fx);
    const draft = ok<Reminder>(store.dispatch({ type: "draftReminder", body: { customer_id: IMRAN, language: "urdu" } }));
    makeComplete(store, 4, IMRAN);
    ok(store.dispatch({ type: "confirmRow", rowId: rowAt(4) }));
    expect(store.dispatch({ type: "approveReminder", reminderId: draft.reminder_id })).toEqual({
      ok: false,
      error: { error_code: "REMINDER_STALE", status: 409, detail: { balance_paisa: 128000 + 56000 } },
    });
    const discarded = ok<Reminder>(store.dispatch({ type: "discardReminder", reminderId: draft.reminder_id }));
    expect(discarded).toMatchObject({ status: "discarded", share_link: null, approved_at: null, delivery: null });
    expect(store.dispatch({ type: "draftReminder", body: { customer_id: IMRAN, language: "urdu" } }).ok).toBe(true);
  });
});

describe("Demo_Store reset", () => {
  it("reset and a new store give the recorded state and the fixture is never changed", () => {
    const pristine = structuredClone(fx);
    const store = createDemoStore(fx);
    makeComplete(store, 1, HAMZA);
    ok(store.dispatch({ type: "confirmRow", rowId: rowAt(1) }));
    expect(store.reset()).toEqual(initialDemoState(fx));
    expect(createDemoStore(fx).getState()).toEqual(initialDemoState(fx));
    expect(fx).toEqual(pristine);
    const action: DemoAction = { type: "reset" };
    expect(reduceDemo(fx, store.getState(), action).state).toEqual(initialDemoState(fx));
  });
});

// Bug condition exploration (demo-fixture-year-fix, Property 1). The page heading says
// "Sept 2026", so the recorded page year and resolved day/month dates must be in 2026.
// **Validates: Requirements 2.1, 2.2, 2.3, 2.4**
describe("Bug condition: the demo page is recorded with year 2026", () => {
  it("the recorded page year is 2026", () => {
    expect(fx.page.year).toBe(2026);
  });

  it("line 1 ('01/09') resolves to 2026-09-01 with the Backend's own confidence", () => {
    const line1 = fx.rows.find((r) => r.line_number === 1)!;
    const date = line1.fields.date;
    expect(date.current).toBe("2026-09-01");
    expect(date.ai).toBe(date.current); // unedited: the value is the read's, not typed in
    expect(date.unclear).toBe(false);
    expect(["high", "medium", "low"]).toContain(date.confidence);
    expect(line1.missing_fields).toEqual(["customer"]);
  });

  it("every resolvable day/month date on the page is an ISO date in 2026", () => {
    // The Backend keeps raw_text only for a date it could not resolve; a plain
    // day/month left unresolved means the page year was missing.
    const unresolvedDayMonth = fx.rows
      .filter((r) => r.fields.date.current === null && /^\d{2}\/\d{2}$/.test(r.fields.date.raw_text ?? ""))
      .map((r) => ({ line: r.line_number, raw_text: r.fields.date.raw_text }));
    expect(unresolvedDayMonth).toEqual([]);
    const notIn2026 = fx.rows
      .filter((r) => r.fields.date.current !== null && !String(r.fields.date.current).startsWith("2026-"))
      .map((r) => ({ line: r.line_number, current: r.fields.date.current }));
    expect(notIn2026).toEqual([]);
  });

  it("linking Hamza on line 1 without a date edit makes it confirm-all eligible and confirmed", () => {
    const store = createDemoStore(fx);
    ok(store.dispatch({ type: "linkCustomer", rowId: rowAt(1), customerId: HAMZA }));
    expect(selectRow(store.getState(), rowAt(1))!.eligible_for_confirm_all).toBe(true);
    const res = ok<{ confirmed: string[]; skipped: { row_id: string; reason: string }[] }>(
      store.dispatch({ type: "confirmAll" }),
    );
    expect(res.skipped.find((s) => s.row_id === rowAt(1))).toBeUndefined();
    expect(res.confirmed).toContain(rowAt(1));
  });
});
