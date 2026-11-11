import { useCallback, useEffect, useRef, useState, type DependencyList } from "react";
import { isAbortError } from "../api/client";

/** A request must run this long before its loading UI appears (Requirement 17.4). */
export const LOADING_DELAY_MS = 400;

export type RequestStatus = "idle" | "loading" | "success" | "error";

export interface RequestState<T> {
  status: RequestStatus;
  data: T | undefined;
  error: unknown;
  /** True only after the request has been loading for more than 400 ms. */
  showLoading: boolean;
  /** Sends the current closure; any earlier request of this hook is aborted. */
  run: () => void;
  /** Re-sends the closure of the last run (Requirement 17.5). */
  retry: () => void;
}

export type RequestFn<T> = (signal: AbortSignal) => Promise<T>;

/** True once `active` has stayed true for `delayMs`; false as soon as it turns false. */
export function useDelayedFlag(active: boolean, delayMs: number = LOADING_DELAY_MS): boolean {
  const [shown, setShown] = useState(false);
  useEffect(() => {
    if (!active) {
      setShown(false);
      return;
    }
    const timer = setTimeout(() => setShown(true), delayMs);
    return () => clearTimeout(timer);
  }, [active, delayMs]);
  return active && shown;
}

/**
 * Runs `fn` when `deps` change (unless `immediate` is false) and tracks its
 * state. A newer run or unmount aborts the older one; its result is ignored.
 */
export function useRequest<T>(
  fn: RequestFn<T>,
  deps: DependencyList,
  opts: { immediate?: boolean } = {},
): RequestState<T> {
  const immediate = opts.immediate ?? true;
  const [status, setStatus] = useState<RequestStatus>("idle");
  const [data, setData] = useState<T | undefined>(undefined);
  const [error, setError] = useState<unknown>(undefined);
  const fnRef = useRef(fn);
  fnRef.current = fn;
  const lastRef = useRef<RequestFn<T> | null>(null);
  const ctrlRef = useRef<AbortController | null>(null);

  const send = useCallback((closure: RequestFn<T>) => {
    ctrlRef.current?.abort();
    const ctrl = new AbortController();
    ctrlRef.current = ctrl;
    lastRef.current = closure;
    setStatus("loading");
    setError(undefined);
    closure(ctrl.signal).then(
      (value) => {
        if (ctrlRef.current !== ctrl) return;
        ctrlRef.current = null;
        setData(value);
        setStatus("success");
      },
      (err: unknown) => {
        if (ctrlRef.current !== ctrl || isAbortError(err)) return;
        ctrlRef.current = null;
        setError(err);
        setStatus("error");
      },
    );
  }, []);

  const run = useCallback(() => send(fnRef.current), [send]);
  const retry = useCallback(() => send(lastRef.current ?? fnRef.current), [send]);

  useEffect(() => {
    if (immediate) send(fnRef.current);
    // Re-runs only when the caller's `deps` change; `fn` is read from a ref.
  }, deps);

  useEffect(
    () => () => {
      ctrlRef.current?.abort();
      ctrlRef.current = null;
    },
    [],
  );

  const showLoading = useDelayedFlag(status === "loading");
  return { status, data, error, showLoading, run, retry };
}
