import { createContext, useCallback, useContext, useMemo, useRef, useState, type ReactNode } from "react";
import type { Notice } from "../api/schemas";

/** A Backend notice (for example `CORRECTION_LOG_FAILED`) waiting to be dismissed. */
export interface AppNotice {
  id: string;
  notice: Notice;
}

export interface NoticeContextValue {
  /** Notices in the order they were pushed; each stays until dismissed. */
  notices: readonly AppNotice[];
  /** Adds a notice and returns its id. */
  push: (notice: Notice) => string;
  dismiss: (id: string) => void;
  clear: () => void;
}

const NoticeContext = createContext<NoticeContextValue | null>(null);

/** In-memory notice list; never written to storage. NoticeBanner renders it. */
export function NoticeProvider({ children }: { children: ReactNode }) {
  const [notices, setNotices] = useState<readonly AppNotice[]>([]);
  const nextId = useRef(0);

  const push = useCallback((notice: Notice) => {
    nextId.current += 1;
    const id = `notice-${nextId.current}`;
    setNotices((list) => [...list, { id, notice }]);
    return id;
  }, []);

  const dismiss = useCallback((id: string) => {
    setNotices((list) => list.filter((n) => n.id !== id));
  }, []);

  const clear = useCallback(() => setNotices([]), []);

  const value = useMemo<NoticeContextValue>(
    () => ({ notices, push, dismiss, clear }),
    [notices, push, dismiss, clear],
  );
  return <NoticeContext.Provider value={value}>{children}</NoticeContext.Provider>;
}

export function useNotices(): NoticeContextValue {
  const ctx = useContext(NoticeContext);
  if (ctx === null) {
    throw new Error("useNotices must be used inside <NoticeProvider>");
  }
  return ctx;
}
