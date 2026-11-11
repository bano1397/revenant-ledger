import { useCallback, useMemo, useState } from "react";

/** Key of one Acknowledged_Field: `${rowId}:${field}`. */
export function ackKey(rowId: string, field: string): string {
  return `${rowId}:${field}`;
}

export interface AckStore {
  isAcknowledged: (rowId: string, field: string) => boolean;
  acknowledge: (rowId: string, field: string) => void;
  /** Forgets every acknowledgement of a row (for example after it is edited). */
  clearRow: (rowId: string) => void;
  size: number;
}

/**
 * Acknowledged_Fields for the current session. Held in memory only and never
 * stored, so a reload shows the Lantern_Glow again (Requirements 11.6, 11.11).
 * Acknowledging sends no request and never changes a stored confidence.
 */
export function useAckStore(): AckStore {
  const [acked, setAcked] = useState<ReadonlySet<string>>(() => new Set());

  const acknowledge = useCallback((rowId: string, field: string) => {
    const key = ackKey(rowId, field);
    setAcked((prev) => (prev.has(key) ? prev : new Set(prev).add(key)));
  }, []);

  const clearRow = useCallback((rowId: string) => {
    const prefix = `${rowId}:`;
    setAcked((prev) => {
      const next = new Set([...prev].filter((k) => !k.startsWith(prefix)));
      return next.size === prev.size ? prev : next;
    });
  }, []);

  return useMemo(
    () => ({
      isAcknowledged: (rowId: string, field: string) => acked.has(ackKey(rowId, field)),
      acknowledge,
      clearRow,
      size: acked.size,
    }),
    [acked, acknowledge, clearRow],
  );
}
