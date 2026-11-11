import type { BBox, PageRow } from "../api/schemas";

/**
 * Ink_Lift_Animation scheduler (Requirement 9). Pure and integer-only so the
 * 2000 ms bound is testable without a browser. It reads rows and never changes
 * them (Requirement 9.12).
 */
export interface InkRowInput {
  rowId: string;
  lineNumber: number;
  bbox: BBox;
}

export interface InkEntry {
  rowId: string;
  lineNumber: number;
  order: number;
  /** When the lift starts. */
  startMs: number;
  /** Ink moves from the photo band to the card. */
  liftMs: number;
  /** Card opacity 0 -> 1 starts. */
  cardFadeStartMs: number;
  cardFadeMs: number;
  /** False -> no ink layer, the card only fades in. */
  liftable: boolean;
}

export interface InkPlan {
  entries: InkEntry[];
  totalMs: number;
}

/** Design budget; the hard requirement is < 2000 ms (Requirement 9.6). */
export const INK_BUDGET_MS = 1800;
export const INK_LIFT_MS = 600;
export const INK_CARD_FADE_MS = 200;
/** The card fade starts when the lift is 60 % done. */
export const INK_CARD_FADE_OFFSET_MS = 360;
export const INK_MAX_STAGGER_MS = 80;
/** Time from a row's start until its card is at rest. */
export const INK_ROW_REST_MS = INK_CARD_FADE_OFFSET_MS + INK_CARD_FADE_MS;

const EMPTY: InkPlan = { entries: [], totalMs: 0 };

const inUnit = (v: number): boolean => Number.isFinite(v) && v >= 0 && v <= 1;

/** All four finite, each in [0, 1], and a non-zero area (`x_min < x_max`, `y_min < y_max`). */
export function isValidBox(b: BBox): boolean {
  return inUnit(b.x_min) && inUnit(b.y_min) && inUnit(b.x_max) && inUnit(b.y_max) && b.x_min < b.x_max && b.y_min < b.y_max;
}

/** The Backend's full-page fallback, exactly (0, 0, 1, 1). */
export function isFullPageBox(b: BBox): boolean {
  return b.x_min === 0 && b.y_min === 0 && b.x_max === 1 && b.y_max === 1;
}

/** Delay between row starts: shrinks as the row count grows, capped at 80 ms. */
export function inkStaggerMs(rowCount: number): number {
  const slots = Math.max(rowCount - 1, 1);
  return Math.min(Math.floor((INK_BUDGET_MS - INK_ROW_REST_MS) / slots), INK_MAX_STAGGER_MS);
}

export function planInkLift(rows: readonly InkRowInput[], reducedMotion: boolean): InkPlan {
  if (reducedMotion || rows.length === 0) return EMPTY;
  const sorted = [...rows].sort((a, b) => a.lineNumber - b.lineNumber);
  const stagger = inkStaggerMs(sorted.length);
  const entries = sorted.map((row, order): InkEntry => {
    const startMs = order * stagger;
    return {
      rowId: row.rowId,
      lineNumber: row.lineNumber,
      order,
      startMs,
      liftMs: INK_LIFT_MS,
      cardFadeStartMs: startMs + INK_CARD_FADE_OFFSET_MS,
      cardFadeMs: INK_CARD_FADE_MS,
      liftable: isValidBox(row.bbox) && !isFullPageBox(row.bbox),
    };
  });
  return { entries, totalMs: (sorted.length - 1) * stagger + INK_ROW_REST_MS };
}

/** Adapter from Backend Page_Rows to scheduler input. */
export function inkRowsFromPageRows(rows: readonly PageRow[]): InkRowInput[] {
  return rows.map((r) => ({ rowId: r.row_id, lineNumber: r.line_number, bbox: r.bbox }));
}
