import type { Confidence, PageRow } from "../api/schemas";
import { ackKey } from "../state/useAckStore";

/** The five fields of a Page_Row, in card order. */
export const FIELD_KEYS = ["date", "customer", "item", "amount_paisa", "type"] as const;
export type FieldKey = (typeof FIELD_KEYS)[number];

/** check = medium (steady outline), glow = low or unclear (pulsing Lantern_Glow). */
export type LanternLevel = "none" | "check" | "glow";
export type LanternReason = "low" | "medium" | "unclear";

export interface LanternState {
  level: LanternLevel;
  reason: LanternReason | null;
  /** True when a "this is right" tap may clear the marker. An unclear field must be edited instead. */
  canAcknowledge: boolean;
}

const NONE: LanternState = { level: "none", reason: null, canAcknowledge: false };

/**
 * Lantern state of one field (Requirements 11.1 to 11.4, 11.6, 11.10).
 * Pure: reads the confidence and never changes it. An acknowledgement only
 * removes the marker of a `low` or `medium` field; an unclear field keeps
 * glowing until an edit makes the Backend return `unclear: false`.
 */
export function lanternState(f: { readonly confidence: Confidence; readonly unclear: boolean }, acknowledged: boolean): LanternState {
  if (f.unclear) return { level: "glow", reason: "unclear", canAcknowledge: false };
  if (acknowledged) return NONE;
  if (f.confidence === "low") return { level: "glow", reason: "low", canAcknowledge: true };
  if (f.confidence === "medium") return { level: "check", reason: "medium", canAcknowledge: true };
  return NONE;
}

export interface ConfirmGate {
  /** Fields whose lantern state is `glow`, in card order. */
  blocking: FieldKey[];
  /** Number shown on the confirm button's lantern badge. */
  badgeCount: number;
}

/**
 * Fields that must be looked at before the card's confirm request is sent
 * (Requirement 11.9). `acked` holds keys `${rowId}:${field}` from `useAckStore`.
 * Medium fields never block.
 */
export function confirmGate(row: PageRow, acked: ReadonlySet<string>): ConfirmGate {
  const blocking = FIELD_KEYS.filter(
    (key) => lanternState(row.fields[key], acked.has(ackKey(row.row_id, key))).level === "glow",
  );
  return { blocking, badgeCount: blocking.length };
}
