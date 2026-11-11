import { describe, expect, it } from "vitest";
import { isFullPageBox, isValidBox, planInkLift, type InkRowInput } from "../../src/lib/inkPlan";

const band = (i: number) => ({ x_min: 0.05, y_min: i * 0.001, x_max: 0.95, y_max: i * 0.001 + 0.001 });
const rows = (n: number): InkRowInput[] => Array.from({ length: n }, (_, i) => ({ rowId: `r${i + 1}`, lineNumber: i + 1, bbox: band(i) }));

describe("planInkLift timings", () => {
  it.each([
    [1, 80, 560],
    [16, 80, 15 * 80 + 560],
    [40, 31, 39 * 31 + 560],
    [200, 6, 199 * 6 + 560],
  ])("%i rows: stagger %i ms, total %i ms", (n, stagger, total) => {
    const plan = planInkLift(rows(n), false);
    expect(plan.entries).toHaveLength(n);
    expect(plan.totalMs).toBe(total);
    expect(plan.totalMs).toBeLessThan(2000);
    plan.entries.forEach((e, i) => {
      expect(e.startMs).toBe(i * stagger);
      expect(e.liftMs).toBe(600);
      expect(e.cardFadeStartMs).toBe(e.startMs + 360);
      expect(e.cardFadeMs).toBe(200);
      expect(e.liftable).toBe(true);
    });
  });

  it("returns no entries and totalMs 0 under Reduced_Motion", () => {
    expect(planInkLift(rows(5), true)).toEqual({ entries: [], totalMs: 0 });
  });

  it("returns an empty plan for no rows", () => {
    expect(planInkLift([], false)).toEqual({ entries: [], totalMs: 0 });
  });

  it("sorts by line number", () => {
    const plan = planInkLift([...rows(3)].reverse(), false);
    expect(plan.entries.map((e) => e.rowId)).toEqual(["r1", "r2", "r3"]);
    expect(plan.entries.map((e) => e.order)).toEqual([0, 1, 2]);
  });

  it("an invalid or full-page row keeps its card slot without a lift", () => {
    const input = rows(4);
    input[1] = { ...input[1], bbox: { x_min: 0.5, y_min: 0.1, x_max: 0.2, y_max: 0.2 } };
    input[2] = { ...input[2], bbox: { x_min: 0, y_min: 0, x_max: 1, y_max: 1 } };
    const plan = planInkLift(input, false);
    expect(plan.entries.map((e) => e.liftable)).toEqual([true, false, false, true]);
    expect(plan.entries[1].startMs).toBe(80);
    expect(plan.entries[1].cardFadeStartMs).toBe(440);
    expect(plan.entries[3].startMs).toBe(240);
  });
});

describe("box classification", () => {
  it("rejects zero-area, out-of-range and non-finite boxes", () => {
    expect(isValidBox({ x_min: 0.2, y_min: 0.1, x_max: 0.2, y_max: 0.3 })).toBe(false);
    expect(isValidBox({ x_min: 0.1, y_min: 0.3, x_max: 0.2, y_max: 0.3 })).toBe(false);
    expect(isValidBox({ x_min: -0.1, y_min: 0.1, x_max: 0.2, y_max: 0.3 })).toBe(false);
    expect(isValidBox({ x_min: 0.1, y_min: 0.1, x_max: 1.1, y_max: 0.3 })).toBe(false);
    expect(isValidBox({ x_min: Number.NaN, y_min: 0.1, x_max: 0.2, y_max: 0.3 })).toBe(false);
    expect(isValidBox({ x_min: 0, y_min: 0, x_max: 1, y_max: 1 })).toBe(true);
    expect(isFullPageBox({ x_min: 0, y_min: 0, x_max: 1, y_max: 1 })).toBe(true);
    expect(isFullPageBox({ x_min: 0, y_min: 0, x_max: 1, y_max: 0.99 })).toBe(false);
  });
});
