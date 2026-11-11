import { createContext, useContext, useMemo, type ReactNode } from "react";

/**
 * Demo Mode state. Minimal for now: Demo Mode is always off. Task 15.6 adds
 * `build`, the in-memory Demo_Store, `enter` and `exit` (Requirement 20).
 */
export interface DemoContextValue {
  on: boolean;
}

const DemoContext = createContext<DemoContextValue | null>(null);

export function DemoProvider({ children }: { children: ReactNode }) {
  const value = useMemo<DemoContextValue>(() => ({ on: false }), []);
  return <DemoContext.Provider value={value}>{children}</DemoContext.Provider>;
}

export function useDemo(): DemoContextValue {
  const ctx = useContext(DemoContext);
  if (ctx === null) {
    throw new Error("useDemo must be used inside <DemoProvider>");
  }
  return ctx;
}
