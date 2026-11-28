import fc from "fast-check";
import { describe, expect, it } from "vitest";
import type { Entry } from "../../src/api/schemas";
import rawFixture from "../../src/demo/fixtures/demo-fixture.json";
import { balanceRecord, daysOverdue, demoBalances, fifoSummary, type FifoEntry } from "../../src/demo/demoFifo";
import {
  createDemoStore,
  initialDemoState,
  selectBalances,
  type DemoAction,
  type DemoState,
} from "../../src/demo/demoStore";
import { validateFixture, type DemoFixture } from "../../src/demo/validateFixture";

const RUNS = { numRuns: 150 };

function loadFixture(): DemoFixture {
  const result = validateFixture(rawFixture);
  if (!result.ok) throw new Error(result.problems.join("\n"));
  return result.fixture;
}

// ------------------------------------------------------------------ Property 32

const isoDate = fc
  .record({ y: fc.integer({ min: 2024, max: 2026 }), m: fc.integer({ min: 1, max: 12 }), d: fc.integer({ min: 1, max: 28 }) })
  .map(({ y, m, d }) => `${y}-${String(m).padStart(2, "0")}-${String(d).padStart(2, "0")}`);

// Small pools make ties on date, amount, notes and source frequent.
const fifoEntry: fc.Arbitrary<FifoEntry> = fc.record({
  amount_paisa: fc.oneof(
    fc.integer({ min: 1, max: 999_999_999_999 }),
    fc.constantFrom(100, 500, 145_000),
  ),
  entry_type: fc.constantFrom("udhaar" as const, "jama" as const),
  entry_date: isoDate,
  notes: fc.constantFrom(null, "", "rice", "paid", "چائے"),
  source: fc.constantFrom("manual", "page:p1:row1", "page:p1:row2", "page:p2:row1"),
});

const entriesAndPermutation = fc
  .array(fifoEntry, { maxLength: 30 })
  .chain((entries) =>
    fc.tuple(fc.constant(entries), fc.shuffledSubarray(entries, { minLength: entries.length, maxLength: entries.length })),
  );

describe("Feature: haunted-ui, Property 32: Demo balances use integer FIFO addition", () => {
  /** **Validates: Requirements 20.20** */
  it("balance is udhaar minus jama, order-independent, oldest unpaid only when positive, safe integers", () => {
    fc.assert(
      fc.property(entriesAndPermutation, isoDate, ([entries, shuffled], referenceDate) => {
        const sum = (type: string) =>
          entries.filter((e) => e.entry_type === type).reduce((s, e) => s + BigInt(e.amount_paisa), 0n);
        const expected = sum("udhaar") - sum("jama");

        const summary = fifoSummary(entries);
        const record = balanceRecord("c", "C", summary, referenceDate);
        expect(BigInt(summary.balance_paisa)).toBe(expected);
        expect(Number.isSafeInteger(record.balance_paisa)).toBe(true);
        expect(Number.isSafeInteger(record.days_overdue) && record.days_overdue >= 0).toBe(true);
        expect(record.is_advance).toBe(expected < 0n);
        expect(record.oldest_unpaid_date === null).toBe(expected <= 0n);

        const again = balanceRecord("c", "C", fifoSummary(shuffled), referenceDate);
        expect(again).toEqual(record);
      }),
      RUNS,
    );
  });
});

// ------------------------------------------------------------------ Property 33

const fx = loadFixture();
const rowIds = [...fx.rows.map((r) => r.row_id), "no-such-row"];
const customerIds = [...fx.customers.map((c) => c.id), "no-such-customer"];

/** Abstract actions; reminder ids are resolved against the state at dispatch time. */
type Step = { kind: "row"; action: DemoAction } | { kind: "reminder"; op: "edit" | "discard" | "approve"; pick: number; text: string };

const rowId = fc.constantFrom(...rowIds);
const patchBody = fc.oneof(
  fc.record(
    {
      date: fc.oneof(isoDate, fc.constant("01/09")),
      customer: fc.constantFrom("Hamza", "Imran", "Zainab", " ayesha ", ""),
      item: fc.constantFrom("rice", "", "tea"),
      amount_paisa: fc.oneof(fc.integer({ min: 1, max: 999_999_999_999 }), fc.constantFrom(0, 12.5)),
      type: fc.constantFrom("udhaar", "jama", "credit"),
    },
    { requiredKeys: [] },
  ),
);

const step: fc.Arbitrary<Step> = fc.oneof(
  fc.record({ rowId, patch: patchBody }).map(({ rowId: id, patch }) => ({ kind: "row" as const, action: { type: "patchRow" as const, rowId: id, patch } })),
  rowId.map((id) => ({ kind: "row" as const, action: { type: "confirmRow" as const, rowId: id } })),
  rowId.map((id) => ({ kind: "row" as const, action: { type: "rejectRow" as const, rowId: id } })),
  rowId.map((id) => ({ kind: "row" as const, action: { type: "restoreRow" as const, rowId: id } })),
  fc.record({ rowId, customerId: fc.constantFrom(...customerIds), saveAlias: fc.boolean() }).map((a) => ({
    kind: "row" as const,
    action: { type: "linkCustomer" as const, ...a },
  })),
  fc.record({ rowId, name: fc.constantFrom(undefined, "Bilal", " ") }).map((a) => ({
    kind: "row" as const,
    action: { type: "createCustomer" as const, ...a },
  })),
  fc.boolean().map((ack) => ({ kind: "row" as const, action: { type: "confirmAll" as const, acknowledgeTotalMismatch: ack } })),
  fc
    .record({ customer_id: fc.constantFrom(...customerIds), language: fc.constantFrom("urdu", "roman_urdu"), include_proof_note: fc.boolean() })
    .map((body) => ({ kind: "row" as const, action: { type: "draftReminder" as const, body } })),
  fc.record({
    op: fc.constantFrom("edit" as const, "discard" as const, "approve" as const),
    pick: fc.nat(5),
    text: fc.constantFrom("Hello", "  ", "سلام"),
  }).map((r) => ({ kind: "reminder" as const, ...r })),
);

function resolve(s: Step, state: DemoState): DemoAction {
  if (s.kind === "row") return s.action;
  const ids = [...state.reminders.map((r) => r.reminder_id), "no-such-reminder"];
  const reminderId = ids[s.pick % ids.length];
  if (s.op === "edit") return { type: "editReminder", reminderId, messageText: s.text };
  return { type: s.op === "discard" ? "discardReminder" : "approveReminder", reminderId };
}

describe("Feature: haunted-ui, Property 33: Demo store reset restores the recorded state", () => {
  /** **Validates: Requirements 20.10** */
  it("after any action sequence, reset equals the recorded state and a new store shows no earlier change", () => {
    const recorded = initialDemoState(fx);
    const pristine = structuredClone(fx);
    fc.assert(
      fc.property(fc.array(step, { maxLength: 25 }), (steps) => {
        const store = createDemoStore(fx);
        for (const s of steps) store.dispatch(resolve(s, store.getState()));
        // Every stored amount stays integer paisa whatever the sequence did.
        for (const e of store.getState().entries as Entry[]) expect(Number.isSafeInteger(e.amount_paisa)).toBe(true);

        expect(store.reset()).toEqual(recorded);
        expect(store.getState()).toEqual(recorded);
        expect(createDemoStore(fx).getState()).toEqual(recorded);
        expect(fx).toEqual(pristine);
      }),
      RUNS,
    );
  });
});

// ------------------------------------------------------------------ demo-fixture-year-fix, Property 2
// Preservation: balances stay the integer-paisa FIFO sum of confirmed entries. Nothing here depends on
// the recorded years, so it passes before and after the fixture is re-recorded.

const RECORDED_BALANCES: Record<string, number> = { Hamza: 45_000, Imran: 128_000, Ayesha: 0 };

function expectFifoBalances(state: DemoState): void {
  const counted = state.entries.filter((e) => e.status === "confirmed" && !e.deleted);
  for (const b of selectBalances(state)) {
    const own = counted.filter((e) => e.customer_id === b.customer_id);
    const sum = (type: string) => own.filter((e) => e.entry_type === type).reduce((s, e) => s + BigInt(e.amount_paisa), 0n);
    expect(Number.isSafeInteger(b.balance_paisa)).toBe(true);
    expect(BigInt(b.balance_paisa)).toBe(sum("udhaar") - sum("jama"));
    expect(Number.isSafeInteger(b.days_overdue) && b.days_overdue >= 0).toBe(true);
    if (b.oldest_unpaid_date === null) expect(b.days_overdue).toBe(0);
    else expect(b.days_overdue).toBe(daysOverdue(b.oldest_unpaid_date, state.reference_date));
  }
}

describe("Feature: demo-fixture-year-fix, Property 2: Preservation - demo balances stay the FIFO sum", () => {
  /** **Validates: Requirements 3.4, 3.5** */
  it("recorded entries give Hamza 45000, Imran 128000, Ayesha 0 paisa for any entry order and reference date", () => {
    const nameOf = new Map(fx.customers.map((c) => [c.id, c.name]));
    fc.assert(
      fc.property(
        fc.shuffledSubarray(fx.entries, { minLength: fx.entries.length, maxLength: fx.entries.length }),
        isoDate,
        (shuffled, referenceDate) => {
          const balances = demoBalances(fx.customers, shuffled, referenceDate);
          const byName = Object.fromEntries(balances.map((b) => [nameOf.get(b.customer_id), b]));
          for (const [name, paisa] of Object.entries(RECORDED_BALANCES)) expect(byName[name]?.balance_paisa).toBe(paisa);
          for (const b of balances) {
            expect(b.days_overdue >= 0).toBe(true);
            // Days come from the reference date, and a date after it gives 0.
            if (b.oldest_unpaid_date !== null && b.oldest_unpaid_date >= referenceDate) expect(b.days_overdue).toBe(0);
          }
        },
      ),
      RUNS,
    );
  });

  /** **Validates: Requirements 3.4, 3.5** */
  it("after any action sequence, every balance is the integer FIFO sum of confirmed entries with days from reference_date", () => {
    expectFifoBalances(createDemoStore(fx).getState());
    fc.assert(
      fc.property(fc.array(step, { maxLength: 25 }), (steps) => {
        const store = createDemoStore(fx);
        for (const s of steps) store.dispatch(resolve(s, store.getState()));
        expectFifoBalances(store.getState());
      }),
      RUNS,
    );
  });
});
