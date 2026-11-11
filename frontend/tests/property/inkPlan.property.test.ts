import fc from "fast-check";
import { describe, expect, it } from "vitest";
import { isValidBox, planInkLift, type InkRowInput } from "../../src/lib/inkPlan";

const RUNS = { numRuns: 100 };

const unitBox = fc
  .tuple(fc.double({ min: 0, max: 1, noNaN: true }), fc.double({ min: 0, max: 1, noNaN: true }), fc.double({ min: 0, max: 1, noNaN: true }), fc.double({ min: 0, max: 1, noNaN: true }))
  .map(([a, b, c, d]) => ({ x_min: Math.min(a, b), x_max: Math.max(a, b), y_min: Math.min(c, d), y_max: Math.max(c, d) }));

/** Any double, with the edge values the requirement names given extra weight. */
const anyNumber = fc.oneof(
  fc.double(),
  fc.double({ min: 0, max: 1, noNaN: true }),
  fc.constantFrom(0, 1, -0, Number.NaN, Infinity, -Infinity, -0.5, 1.5, Number.MIN_VALUE, 1 + Number.EPSILON),
);
const anyBox = fc.record({ x_min: anyNumber, y_min: anyNumber, x_max: anyNumber, y_max: anyNumber });
const fullPage = fc.constant({ x_min: 0, y_min: 0, x_max: 1, y_max: 1 });
const mixedBox = fc.oneof(unitBox, anyBox, fullPage);

/** 0..200 rows with distinct line numbers in shuffled input order. */
const rowList = fc
  .uniqueArray(fc.integer({ min: 1, max: 10_000 }), { maxLength: 200 })
  .chain((lines) => fc.tuple(fc.shuffledSubarray(lines, { minLength: lines.length }), fc.array(mixedBox, { minLength: lines.length, maxLength: lines.length })))
  .map(([lines, boxes]): InkRowInput[] => lines.map((lineNumber, i) => ({ rowId: `row-${lineNumber}`, lineNumber, bbox: boxes[i] })));

describe("Feature: haunted-ui, Property 18: Ink_Lift schedule bounds and order", () => {
  // **Validates: Requirements 9.4, 9.5, 9.6, 9.8**
  it("entries are sorted by line number, start times non-decreasing, all cards at rest before totalMs < 2000", () => {
    fc.assert(
      fc.property(rowList, (rows) => {
        const plan = planInkLift(rows, false);
        expect(plan.entries).toHaveLength(rows.length);
        expect(plan.totalMs).toBeLessThan(2000);
        expect(Number.isInteger(plan.totalMs)).toBe(true);
        plan.entries.forEach((e, i) => {
          expect(e.order).toBe(i);
          expect(Number.isInteger(e.startMs) && Number.isInteger(e.cardFadeStartMs)).toBe(true);
          expect(e.cardFadeStartMs + e.cardFadeMs).toBeLessThanOrEqual(plan.totalMs);
          if (i > 0) {
            const prev = plan.entries[i - 1];
            expect(e.lineNumber).toBeGreaterThan(prev.lineNumber);
            expect(e.startMs).toBeGreaterThanOrEqual(prev.startMs);
          }
        });
      }),
      RUNS,
    );
  });

  it("under Reduced_Motion returns no entries and totalMs 0", () => {
    fc.assert(
      fc.property(rowList, (rows) => {
        expect(planInkLift(rows, true)).toEqual({ entries: [], totalMs: 0 });
      }),
      RUNS,
    );
  });
});

describe("Feature: haunted-ui, Property 19: Bounding box classification", () => {
  // **Validates: Requirements 9.9**
  const inRange = (v: number) => Number.isFinite(v) && v >= 0 && v <= 1;

  it("isValidBox is true iff all four are finite, in 0..1, x_min < x_max and y_min < y_max", () => {
    fc.assert(
      fc.property(fc.oneof(anyBox, unitBox), (b) => {
        const expected = inRange(b.x_min) && inRange(b.y_min) && inRange(b.x_max) && inRange(b.y_max) && b.x_min < b.x_max && b.y_min < b.y_max;
        expect(isValidBox(b)).toBe(expected);
      }),
      RUNS,
    );
  });

  it("invalid and full-page rows are not liftable but keep a card slot; entry count equals row count", () => {
    fc.assert(
      fc.property(rowList, (rows) => {
        const plan = planInkLift(rows, false);
        expect(plan.entries).toHaveLength(rows.length);
        const byId = new Map(plan.entries.map((e) => [e.rowId, e]));
        for (const row of rows) {
          const entry = byId.get(row.rowId);
          expect(entry).toBeDefined();
          const b = row.bbox;
          const full = b.x_min === 0 && b.y_min === 0 && b.x_max === 1 && b.y_max === 1;
          const valid = inRange(b.x_min) && inRange(b.y_min) && inRange(b.x_max) && inRange(b.y_max) && b.x_min < b.x_max && b.y_min < b.y_max;
          expect(entry!.liftable).toBe(valid && !full);
          expect(entry!.cardFadeMs).toBeGreaterThan(0);
        }
      }),
      RUNS,
    );
  });
});
