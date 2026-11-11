import type { ApiError } from "../../api/errors";
import type { PageRow } from "../../api/schemas";
import type { FieldKey } from "../../lib/lantern";

/** Kinds of per-card request; at most one of each is in flight per card (Requirement 10.12). */
export type RowActionKind = "patch" | "confirm" | "reject" | "restore" | "customer";

export interface RowError {
  kind: RowActionKind;
  error: ApiError;
}

/**
 * Page Review row state. Rows are keyed by `row_id`; the Backend's row is
 * the only source of field values, so a success replaces the row with the
 * response and a failure leaves it as it was (Requirement 10.34).
 */
export interface RowState {
  rows: ReadonlyMap<string, PageRow>;
  /** Request kinds in flight per row. */
  pending: ReadonlyMap<string, ReadonlySet<RowActionKind>>;
  /** Last failed request per row, for inline display; cleared by the next success. */
  errors: ReadonlyMap<string, RowError>;
  /** Open field editors per row, in opening order (used from task 8.2). */
  editors: ReadonlyMap<string, readonly FieldKey[]>;
  /** `${rowId}:${field}` of editors holding unsaved text (unsaved-edit guard, task 8.4). */
  dirty: ReadonlySet<string>;
}

export type RowAction =
  /** `replace`: the full list (drops rows not in it). Otherwise upsert, used for a partial load. */
  | { type: "loaded"; rows: readonly PageRow[]; replace: boolean }
  | { type: "started"; rowId: string; kind: RowActionKind }
  | { type: "succeeded"; rowId: string; kind: RowActionKind; row: PageRow }
  | { type: "failed"; rowId: string; kind: RowActionKind; error: ApiError }
  | { type: "clearError"; rowId: string }
  | { type: "openEditor"; rowId: string; field: FieldKey }
  | { type: "closeEditor"; rowId: string; field: FieldKey }
  | { type: "setDirty"; rowId: string; field: FieldKey; dirty: boolean };

export const initialRowState: RowState = {
  rows: new Map(),
  pending: new Map(),
  errors: new Map(),
  editors: new Map(),
  dirty: new Set(),
};

const dirtyKey = (rowId: string, field: FieldKey) => `${rowId}:${field}`;

function withKind(
  pending: RowState["pending"],
  rowId: string,
  kind: RowActionKind,
  on: boolean,
): RowState["pending"] {
  const kinds = new Set(pending.get(rowId));
  if (on) kinds.add(kind);
  else kinds.delete(kind);
  const next = new Map(pending);
  if (kinds.size === 0) next.delete(rowId);
  else next.set(rowId, kinds);
  return next;
}

function without<V>(map: ReadonlyMap<string, V>, key: string): ReadonlyMap<string, V> {
  if (!map.has(key)) return map;
  const next = new Map(map);
  next.delete(key);
  return next;
}

export function rowReducer(state: RowState, action: RowAction): RowState {
  switch (action.type) {
    case "loaded": {
      const rows = new Map(action.replace ? [] : state.rows);
      for (const row of action.rows) rows.set(row.row_id, row);
      return { ...state, rows };
    }
    case "started":
      return { ...state, pending: withKind(state.pending, action.rowId, action.kind, true) };
    case "succeeded": {
      const rows = new Map(state.rows);
      rows.set(action.row.row_id, action.row);
      return {
        ...state,
        rows,
        pending: withKind(state.pending, action.rowId, action.kind, false),
        errors: without(state.errors, action.rowId),
      };
    }
    case "failed": {
      const errors = new Map(state.errors);
      errors.set(action.rowId, { kind: action.kind, error: action.error });
      return { ...state, pending: withKind(state.pending, action.rowId, action.kind, false), errors };
    }
    case "clearError":
      return { ...state, errors: without(state.errors, action.rowId) };
    case "openEditor": {
      const open = state.editors.get(action.rowId) ?? [];
      if (open.includes(action.field)) return state;
      const editors = new Map(state.editors);
      editors.set(action.rowId, [...open, action.field]);
      return { ...state, editors };
    }
    case "closeEditor": {
      const open = (state.editors.get(action.rowId) ?? []).filter((f) => f !== action.field);
      const editors = new Map(state.editors);
      if (open.length === 0) editors.delete(action.rowId);
      else editors.set(action.rowId, open);
      const dirty = new Set(state.dirty);
      dirty.delete(dirtyKey(action.rowId, action.field));
      return { ...state, editors, dirty };
    }
    case "setDirty": {
      const key = dirtyKey(action.rowId, action.field);
      if (state.dirty.has(key) === action.dirty) return state;
      const dirty = new Set(state.dirty);
      if (action.dirty) dirty.add(key);
      else dirty.delete(key);
      return { ...state, dirty };
    }
  }
}

/** Rows by `line_number` ascending; stable for equal numbers (Requirement 10.3). */
export function sortRows(rows: Iterable<PageRow>): PageRow[] {
  return [...rows]
    .map((row, index) => ({ row, index }))
    .sort((a, b) => a.row.line_number - b.row.line_number || a.index - b.index)
    .map(({ row }) => row);
}
