import { Link } from "react-router-dom";
import type { MessageKey } from "../i18n";
import { ROUTE_PATTERNS } from "../routes";
import { useLanguage } from "../state/LanguageProvider";
import { FOCUS_RING } from "./Button";
import { Icon, type IconName } from "./Icon";

interface NavItem {
  to: string;
  labelKey: MessageKey;
  icon: IconName;
  /** Path prefix of the item's sub-screens (Page Review belongs to Scan). */
  childPrefix: string;
}

export const NAV_ITEMS: readonly NavItem[] = [
  { to: ROUTE_PATTERNS.capture, labelKey: "nav.scan", icon: "camera", childPrefix: "/pages/" },
  { to: ROUTE_PATTERNS.customers, labelKey: "nav.customers", icon: "customers", childPrefix: "/customers/" },
  { to: ROUTE_PATTERNS.reminders, labelKey: "nav.reminders", icon: "remind", childPrefix: "/reminders/" },
  { to: ROUTE_PATTERNS.ask, labelKey: "nav.ask", icon: "ask", childPrefix: "/ask/" },
  { to: ROUTE_PATTERNS.reports, labelKey: "nav.reports", icon: "reports", childPrefix: "/reports/" },
];

/** The item for `pathname`, or undefined (privacy and not-found have none). */
export function currentNavItem(pathname: string): NavItem | undefined {
  return NAV_ITEMS.find((item) => pathname === item.to || pathname.startsWith(item.childPrefix));
}

/**
 * Five destinations with icon and label (Requirement 5.16). At 767 px or less
 * it is a bar fixed to the bottom; from 768 px (`md`) it sits in the header.
 * The row follows the document direction, so Urdu mirrors the order (5.17).
 */
export function BottomNav({ pathname }: { pathname: string }) {
  const { t } = useLanguage();
  const current = currentNavItem(pathname);
  return (
    <nav
      aria-label={t("shell.mainNav")}
      className="fixed inset-x-0 bottom-0 z-20 border-t border-night-600 bg-night-900 md:static md:border-t-0 md:bg-transparent"
    >
      <ul className="mx-auto flex max-w-3xl items-stretch justify-between gap-2 px-2 py-1 md:justify-start">
        {NAV_ITEMS.map((item) => {
          const isCurrent = item === current;
          return (
            <li key={item.to} className="flex-1 md:flex-none">
              <Link
                to={item.to}
                aria-current={isCurrent ? "page" : undefined}
                className={[
                  "flex min-h-14 min-w-12 flex-col items-center justify-center gap-1 rounded-lg px-2 text-xs font-semibold md:flex-row md:text-sm",
                  // Current item: colour plus underline, never colour alone (Requirement 5.10).
                  isCurrent ? "bg-night-700 text-lantern-300 underline underline-offset-4" : "text-paper-100 hover:bg-night-800",
                  FOCUS_RING,
                ].join(" ")}
              >
                <Icon name={item.icon} size={22} />
                <span>{t(item.labelKey)}</span>
              </Link>
            </li>
          );
        })}
      </ul>
    </nav>
  );
}
