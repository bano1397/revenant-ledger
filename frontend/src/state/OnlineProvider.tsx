import { createContext, useContext, useMemo, useSyncExternalStore, type ReactNode } from "react";
import { useDemo } from "./DemoProvider";

export interface OnlineContextValue {
  /** `navigator.onLine` as last reported by the browser. */
  online: boolean;
  /**
   * Whether a button that sends a state-changing request may be enabled.
   * False while offline (Requirement 17.6); Demo Mode sends no request, so it
   * stays true there. Mutating buttons use `disabled={!canMutate || pending}`.
   */
  canMutate: boolean;
}

const OnlineContext = createContext<OnlineContextValue | null>(null);

function subscribe(onChange: () => void): () => void {
  window.addEventListener("online", onChange);
  window.addEventListener("offline", onChange);
  return () => {
    window.removeEventListener("online", onChange);
    window.removeEventListener("offline", onChange);
  };
}

function readOnline(): boolean {
  try {
    return typeof navigator === "undefined" || navigator.onLine !== false;
  } catch {
    return true;
  }
}

/** Tracks `online`/`offline` events; the state updates in the same task as the event (Requirement 17.7). */
export function OnlineProvider({ children }: { children: ReactNode }) {
  const online = useSyncExternalStore(subscribe, readOnline, () => true);
  const { on: demoOn } = useDemo();
  const value = useMemo<OnlineContextValue>(
    () => ({ online, canMutate: online || demoOn }),
    [online, demoOn],
  );
  return <OnlineContext.Provider value={value}>{children}</OnlineContext.Provider>;
}

export function useOnline(): OnlineContextValue {
  const ctx = useContext(OnlineContext);
  if (ctx === null) {
    throw new Error("useOnline must be used inside <OnlineProvider>");
  }
  return ctx;
}
