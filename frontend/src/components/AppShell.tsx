import type { ReactNode } from "react";
import { Link, useLocation } from "react-router-dom";
import { ROUTE_PATTERNS } from "../routes";
import { useDemo } from "../state/DemoProvider";
import { useLanguage } from "../state/LanguageProvider";
import { useNotices } from "../state/NoticeProvider";
import { BottomNav } from "./BottomNav";
import { FOCUS_RING } from "./Button";
import { DemoBadge, DemoExitControl } from "./DemoBadge";
import { Icon } from "./Icon";
import { LanguageSwitch } from "./LanguageSwitch";
import { NoticeBanner } from "./NoticeBanner";
import { OfflineBanner } from "./OfflineBanner";

export const MAIN_ID = "main";

export interface AppShellProps {
  children: ReactNode;
  /** Demo_Badge, rendered on every screen while Demo Mode is on (Requirement 20.7). */
  demoBadge?: ReactNode;
}

/**
 * Chrome around every screen: skip link, header (app name, Language_Switch,
 * navigation), offline banner, main region and privacy link. The shell has no
 * `h1`; each screen renders exactly one.
 */
export function AppShell({ children, demoBadge = <DemoBadge /> }: AppShellProps) {
  const { t } = useLanguage();
  const { on: demoOn } = useDemo();
  const { pathname } = useLocation();
  const { notices, dismiss } = useNotices();
  return (
    <div className="flex min-h-screen flex-col">
      <a
        href={`#${MAIN_ID}`}
        className={`sr-only focus:not-sr-only focus:fixed focus:start-2 focus:top-2 focus:z-50 focus:rounded-lg focus:bg-lantern-400 focus:px-4 focus:py-3 focus:text-ink-900 ${FOCUS_RING}`}
      >
        {t("shell.skipToMain")}
      </a>
      <header className="border-b border-night-600 bg-night-900">
        <div className="mx-auto flex max-w-3xl flex-wrap items-center justify-between gap-2 px-3 py-2">
          <Link
            to={ROUTE_PATTERNS.capture}
            className={`flex min-h-12 items-center gap-2 rounded-lg px-1 text-lg font-bold text-paper-50 ${FOCUS_RING}`}
          >
            <img src="/revenant-icon-192.png" alt={t("app.logoAlt")} width={32} height={32} className="h-8 w-8 rounded-lg" />
            <span>{t("app.name")}</span>
          </Link>
          <LanguageSwitch />
        </div>
        {demoOn ? (
          <div className="mx-auto flex max-w-3xl flex-wrap items-center justify-between gap-2 px-3 pb-2">
            <div data-slot="demo-badge">{demoBadge}</div>
            <DemoExitControl />
          </div>
        ) : null}
        <div className="mx-auto max-w-3xl">
          <BottomNav pathname={pathname} />
        </div>
      </header>
      <OfflineBanner />
      {/* Always mounted, so a pushed notice lands in an existing container (Requirements 3.26, 3.27). */}
      <div data-testid="notice-list" className="mx-auto flex w-full max-w-3xl flex-col gap-2 px-4 pt-2 empty:hidden">
        {notices.map((n) => (
          <NoticeBanner key={n.id} notice={n.notice} onDismiss={() => dismiss(n.id)} />
        ))}
      </div>
      {/* Switching Demo Mode remounts the screen, so it re-requests through the new transport. */}
      <main key={demoOn ? "demo" : "live"} id={MAIN_ID} tabIndex={-1} className="mx-auto w-full max-w-3xl flex-1 px-4 py-4 md:pb-8">
        {children}
      </main>
      <footer className="mx-auto w-full max-w-3xl px-4 pb-24 md:pb-6">
        <Link
          to={ROUTE_PATTERNS.privacy}
          className={`inline-flex min-h-12 items-center gap-2 rounded-lg px-2 text-paper-100 underline ${FOCUS_RING}`}
        >
          <Icon name="lock" size={20} />
          <span>{t("shell.privacy")}</span>
        </Link>
      </footer>
    </div>
  );
}
