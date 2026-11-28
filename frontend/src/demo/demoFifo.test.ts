import { describe, expect, it } from "vitest";
import type { Entry } from "../api/schemas";
import rawFixture from "./fixtures/demo-fixture.json";
import { compareCodePoints, daysOverdue, demoBalances, fifoSummary, sumPaisa } from "./demoFifo";
import { validateFixture, type DemoFixture } from "./validateFixture";

// Requirement 20.20: demo balances mirror backend/app/services/balance.py.

function fixture(): DemoFixture {
  const result = validateFixture(rawFixture);
  if (!result.ok) throw new Error(result.problems.join("\n"));
  return result.fixture;
}

let n = 0;
function entry(over: Partial<Entry>): Entry {
  n += 1;
  return {
    id: `e${n}`,
    customer_id: "c1",
    amount_paisa: 100,
    entry_type: "udhaar",
    entry_date: "2025-01-01",
    source: "manual",
    status: "confirmed",
    notes: null,
    deleted: false,
    created_at: "2025-01-01T00:00:00",
    confidence_amount: null,
    confidence_type: null,
    confidence_date: null,
    ...over,
  };
}

describe("demoFifo against the recorded Backend output", () => {
  it("recomputes exactly the recorded balances, in the recorded order", () => {
    const fx = fixture();
    expect(demoBalances(fx.customers, fx.entries, fx.reference_date)).toEqual(fx.balances);
  });

  it("takes days overdue from reference_date, not the device clock", () => {
    const fx = fixture();
    for (const b of fx.balances.filter((x) => x.oldest_unpaid_date !== null)) {
      expect(b.oldest_unpaid_date!.startsWith("2026-")).toBe(true);
      expect(daysOverdue(b.oldest_unpaid_date!, fx.reference_date)).toBe(b.days_overdue);
      expect(b.days_overdue).toBeLessThan(365);
    }
    expect(daysOverdue("2026-09-01", "2026-11-28")).toBe(88);
    expect(daysOverdue("2026-11-29", "2026-11-28")).toBe(0);
  });
});

describe("demoFifo ordering and tie-breaks (balance.py _sort_key)", () => {
  it("covers the oldest date first", () => {
    const old = entry({ entry_date: "2025-01-01", amount_paisa: 500 });
    const newer = entry({ entry_date: "2025-02-01", amount_paisa: 500 });
    const jama = entry({ entry_type: "jama", amount_paisa: 500 });
    const s = fifoSummary([newer, jama, old]);
    expect(s.balance_paisa).toBe(500);
    expect(s.oldest_unpaid).toBe(newer);
  });

  it("on the same date puts the larger amount first", () => {
    const small = entry({ amount_paisa: 100 });
    const big = entry({ amount_paisa: 300 });
    expect(fifoSummary([small, big]).oldest_unpaid).toBe(big);
    // A jama covering the big one moves the oldest unpaid to the small one.
    expect(fifoSummary([small, big, entry({ entry_type: "jama", amount_paisa: 300 })]).oldest_unpaid).toBe(small);
  });

  it("then sorts notes ascending with null last, then source", () => {
    const nullNotes = entry({ notes: null, source: "a" });
    const b = entry({ notes: "b", source: "z" });
    const a = entry({ notes: "a", source: "z" });
    expect(fifoSummary([nullNotes, b, a]).oldest_unpaid).toBe(a);
    const s1 = entry({ notes: "x", source: "page:p:row2" });
    const s2 = entry({ notes: "x", source: "page:p:row1" });
    expect(fifoSummary([s1, s2]).oldest_unpaid).toBe(s2);
  });

  it("a fully paid or advance balance has no oldest unpaid entry", () => {
    const u = entry({ amount_paisa: 100 });
    expect(fifoSummary([u, entry({ entry_type: "jama", amount_paisa: 100 })])).toEqual({
      balance_paisa: 0,
      oldest_unpaid: null,
    });
    const adv = fifoSummary([u, entry({ entry_type: "jama", amount_paisa: 250 })]);
    expect(adv).toEqual({ balance_paisa: -150, oldest_unpaid: null });
    const [rec] = demoBalances(
      [{ id: "c1", name: "A", deleted: false }],
      [u, entry({ entry_type: "jama", amount_paisa: 250 })],
      "2025-06-01",
    );
    expect(rec).toMatchObject({ balance_paisa: -150, is_advance: true, days_overdue: 0, oldest_unpaid_date: null });
  });

  it("counts only confirmed, non-deleted entries and skips deleted customers", () => {
    const rows = demoBalances(
      [
        { id: "c1", name: "A", deleted: false },
        { id: "c2", name: "B", deleted: true },
      ],
      [
        entry({ amount_paisa: 100 }),
        entry({ amount_paisa: 900, status: "proposed" }),
        entry({ amount_paisa: 900, deleted: true }),
        entry({ customer_id: "c2", amount_paisa: 5 }),
      ],
      "2025-01-03",
    );
    expect(rows).toEqual([
      {
        customer_id: "c1",
        customer_name: "A",
        balance_paisa: 100,
        is_advance: false,
        days_overdue: 2,
        oldest_unpaid_date: "2025-01-01",
      },
    ]);
  });

  it("refuses a non-integer amount instead of adding it", () => {
    expect(() => sumPaisa([100, 0.5])).toThrow(RangeError);
    expect(() => fifoSummary([entry({ amount_paisa: 1.5 })])).toThrow(RangeError);
  });

  it("compares strings by code point like Python", () => {
    // U+FF5E (BMP) sorts before U+1F600 by code point, after it by UTF-16 unit.
    expect(compareCodePoints("\uFF5E", "\u{1F600}")).toBe(-1);
    expect(compareCodePoints("a", "ab")).toBe(-1);
    expect(compareCodePoints("b", "a")).toBe(1);
  });
});

// Bug condition exploration (demo-fixture-year-fix, Property 1): the earlier history
// shares the page heading's year, so balances are in 2026 and under a year overdue.
// **Validates: Requirements 2.5, 2.7**
describe("Bug condition: the recorded history is in 2026", () => {
  it("every oldest unpaid date is in 2026 and days overdue are measured from reference_date", () => {
    const fx = fixture();
    const dated = fx.balances.filter((b) => b.oldest_unpaid_date !== null);
    expect(dated.length).toBeGreaterThan(0);
    for (const b of dated) {
      const got = { name: b.customer_name, date: b.oldest_unpaid_date, days: b.days_overdue };
      expect(got.date!.startsWith("2026-"), JSON.stringify(got)).toBe(true);
      expect(b.days_overdue, JSON.stringify(got)).toBe(daysOverdue(b.oldest_unpaid_date!, fx.reference_date));
      expect(b.days_overdue, JSON.stringify(got)).toBeLessThan(365);
    }
  });

  it("every recorded entry and the monthly summary are in 2026", () => {
    const fx = fixture();
    expect(fx.entries.map((e) => e.entry_date).filter((d) => !d.startsWith("2026-"))).toEqual([]);
    expect(fx.summary.year).toBe(2026);
    expect(fx.reminder_draft.oldest_unpaid_date?.startsWith("2026-")).toBe(true);
  });
});
