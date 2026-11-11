import { useCallback, useEffect, useState } from "react";
import { imports } from "../../api/endpoints";
import type { Import } from "../../api/schemas";

/** Time between two polls of `GET /imports/{import_id}` (Requirement 15.6). */
export const POLL_INTERVAL_MS = 3000;

export interface ImportPolling {
  /** The last import record the Backend returned, or null before the first one. */
  record: Import | null;
  /** True after a failed poll, until the next poll succeeds (Requirement 15.7). */
  connectionProblem: boolean;
  /** Shows `next` (from `POST /imports`, `.../resume` or a first load) and polls again while it is `processing`. */
  replace: (next: Import | null) => void;
}

/**
 * Polls `GET /imports/{import_id}` every 3 s while `status` is `processing`
 * (Requirements 15.6, 15.7). Uses a `setTimeout` chain, so a poll starts
 * only after the previous one answered. A failed poll keeps the last record
 * and retries at the next interval. Unmount clears the timer and aborts a
 * running poll.
 */
export function useImportPolling(initial: Import | null = null): ImportPolling {
  const [record, setRecord] = useState<Import | null>(initial);
  const [connectionProblem, setConnectionProblem] = useState(false);
  const importId = record?.import_id;
  const processing = record?.status === "processing";

  useEffect(() => {
    if (importId === undefined || !processing) return undefined;
    let stopped = false;
    let timer: ReturnType<typeof setTimeout> | undefined;
    let controller: AbortController | undefined;
    const schedule = () => {
      timer = setTimeout(() => void poll(), POLL_INTERVAL_MS);
    };
    const poll = async () => {
      controller = new AbortController();
      try {
        const next = await imports.getImport(importId, { signal: controller.signal });
        if (stopped) return;
        setConnectionProblem(false);
        setRecord(next);
        if (next.status === "processing") schedule();
      } catch {
        if (stopped) return;
        setConnectionProblem(true);
        schedule();
      }
    };
    schedule();
    return () => {
      stopped = true;
      if (timer !== undefined) clearTimeout(timer);
      controller?.abort();
    };
  }, [importId, processing]);

  const replace = useCallback((next: Import | null) => {
    setConnectionProblem(false);
    setRecord(next);
  }, []);

  return { record, connectionProblem, replace };
}
