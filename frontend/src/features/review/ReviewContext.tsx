import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useReducer,
  useRef,
  useState,
  type Dispatch,
  type ReactNode,
} from "react";
import { isAbortError } from "../../api/client";
import { pages } from "../../api/endpoints";
import { isApiError, networkError, type ApiError } from "../../api/errors";
import type { Page, PageRow } from "../../api/schemas";
import { singleFlight, type SingleFlight } from "../../lib/singleFlight";
import { useAckStore, type AckStore } from "../../state/useAckStore";
import { useSpeechOutput, type SpeechOutput } from "../../state/useSpeechOutput";
import { initialRowState, rowReducer, sortRows, type RowAction, type RowActionKind, type RowState } from "./rowState";

export type RowActionResult<T> = { ok: true; value: T } | { ok: false; error: ApiError } | { ok: false; aborted: true };

export interface ReviewContextValue {
  pageId: string;
  /** The page from `GET /pages/{id}`; undefined until it loads. */
  page: Page | undefined;
  /** Replace the page, for example after confirm-all (task 8.4). */
  setPage: (page: Page) => void;
  /** `GET /pages/{id}` again (row counts, arithmetic and status change after row actions). */
  refreshPage: () => Promise<void>;
  /** Rows sorted by `line_number`. */
  rows: readonly PageRow[];
  state: RowState;
  dispatch: Dispatch<RowAction>;
  /**
   * Send one per-card request through `singleFlight` keyed by `rowId + kind`.
   * While it runs, `isPending(rowId, kind)` is true; a second call returns the
   * same promise and sends nothing. On success the row is replaced by
   * `rowOf(response)`; on failure the row is unchanged and the error is stored
   * in `state.errors` (Requirements 10.11, 10.12, 10.34, 17.8).
   */
  runRowAction: <T>(
    rowId: string,
    kind: RowActionKind,
    send: (signal: AbortSignal) => Promise<T>,
    rowOf: (value: T) => PageRow,
  ) => Promise<RowActionResult<T>>;
  isPending: (rowId: string, kind: RowActionKind) => boolean;
  /** Acknowledged_Fields of this screen, in memory only (Requirement 11.11). */
  acks: AckStore;
  /** One Speech_Output for every read-aloud button of the screen (Requirement 6.9). */
  speech: SpeechOutput;
}

const ReviewContext = createContext<ReviewContextValue | null>(null);

function toApiError(error: unknown): ApiError {
  return isApiError(error) ? error : networkError(error);
}

/**
 * Row reducer, page, ack store and speech for one Page Review screen. Mount
 * it with `key={pageId}` so another page starts from an empty state.
 */
export function ReviewProvider({ pageId, children }: { pageId: string; children: ReactNode }) {
  const [state, dispatch] = useReducer(rowReducer, initialRowState);
  const [page, setPage] = useState<Page | undefined>(undefined);
  const acks = useAckStore();
  const speech = useSpeechOutput();
  const flights = useRef(new Map<string, SingleFlight<[() => Promise<unknown>], unknown>>());
  // Aborts every request of this screen on unmount; created again on the next call.
  const ctrl = useRef<AbortController | null>(null);
  const currentSignal = useCallback(() => (ctrl.current ??= new AbortController()).signal, []);
  useEffect(
    () => () => {
      ctrl.current?.abort();
      ctrl.current = null;
    },
    [],
  );

  const runRowAction = useCallback(
    <T,>(
      rowId: string,
      kind: RowActionKind,
      send: (signal: AbortSignal) => Promise<T>,
      rowOf: (value: T) => PageRow,
    ): Promise<RowActionResult<T>> => {
      const key = `${rowId}:${kind}`;
      let flight = flights.current.get(key);
      if (flight === undefined) {
        flight = singleFlight((task: () => Promise<unknown>) => task());
        flights.current.set(key, flight);
      }
      const task = async (): Promise<RowActionResult<T>> => {
        const signal = currentSignal();
        dispatch({ type: "started", rowId, kind });
        try {
          const value = await send(signal);
          if (signal.aborted) return { ok: false, aborted: true };
          dispatch({ type: "succeeded", rowId, kind, row: rowOf(value) });
          return { ok: true, value };
        } catch (error) {
          if (signal.aborted || isAbortError(error)) return { ok: false, aborted: true };
          const apiError = toApiError(error);
          dispatch({ type: "failed", rowId, kind, error: apiError });
          return { ok: false, error: apiError };
        }
      };
      return flight(task) as Promise<RowActionResult<T>>;
    },
    [currentSignal],
  );

  const isPending = useCallback(
    (rowId: string, kind: RowActionKind) => state.pending.get(rowId)?.has(kind) ?? false,
    [state.pending],
  );

  const refreshPage = useCallback(async () => {
    const signal = currentSignal();
    try {
      const next = await pages.getPage(pageId, { signal });
      if (!signal.aborted) setPage(next);
    } catch {
      // A failed refresh keeps the page already shown; the next action refreshes again.
    }
  }, [pageId, currentSignal]);

  const rows = useMemo(() => sortRows(state.rows.values()), [state.rows]);

  const value = useMemo<ReviewContextValue>(
    () => ({ pageId, page, setPage, refreshPage, rows, state, dispatch, runRowAction, isPending, acks, speech }),
    [pageId, page, refreshPage, rows, state, runRowAction, isPending, acks, speech],
  );
  return <ReviewContext.Provider value={value}>{children}</ReviewContext.Provider>;
}

export function useReview(): ReviewContextValue {
  const ctx = useContext(ReviewContext);
  if (ctx === null) throw new Error("useReview must be used inside <ReviewProvider>");
  return ctx;
}
