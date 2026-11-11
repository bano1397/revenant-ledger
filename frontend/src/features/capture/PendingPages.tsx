import { pages } from "../../api/endpoints";
import type { Page } from "../../api/schemas";
import { resolveImageUrl } from "../../api/urls";
import { Button } from "../../components/Button";
import { Icon } from "../../components/Icon";
import { Skeleton } from "../../components/Skeleton";
import { useLanguage } from "../../state/LanguageProvider";
import { useRequest } from "../../state/useRequest";

/** Waiting pages shown on the Camera/Upload screen (Requirement 8.9). */
export const PENDING_LIMIT = 50;
/** `GET /pages?status=pending_read` gets its own 15 s limit (Requirement 8.10). */
export const PENDING_TIMEOUT_MS = 15_000;

export interface PendingPagesProps {
  /** Reads a stored page again through `POST /pages/{id}/read`; `photoUrl` is its thumbnail. */
  onReadAgain: (pageId: string, photoUrl: string) => void;
  disabled?: boolean;
}

/**
 * Newest first. The Backend already orders `GET /pages` by `created_at`
 * descending; the stable sort keeps that order and guards other transports.
 */
export function newestFirst(items: readonly Page[]): Page[] {
  const time = (p: Page) => {
    const ms = Date.parse(p.created_at);
    return Number.isNaN(ms) ? Number.NEGATIVE_INFINITY : ms;
  };
  return [...items].sort((a, b) => time(b) - time(a));
}

/**
 * Pages that were stored but not read yet (Requirements 8.9, 8.10). A failed
 * list shows its own message and retry; it never blocks the capture buttons.
 */
export function PendingPages({ onReadAgain, disabled = false }: PendingPagesProps) {
  const { t, formatNumber } = useLanguage();
  const list = useRequest(
    (signal) =>
      pages.listPages({ status: "pending_read", limit: PENDING_LIMIT }, { signal, timeoutMs: PENDING_TIMEOUT_MS }),
    [],
  );

  if (list.status === "error") {
    return (
      <section
        role="alert"
        data-testid="pending-pages-error"
        className="flex flex-col gap-3 rounded-2xl border-2 border-night-600 p-4"
      >
        <p className="flex items-start gap-2 text-base">
          <Icon name="warning" size={24} />
          <span>{t("capture.pending.loadFailed")}</span>
        </p>
        <Button icon="retry" label={t("capture.pending.retry")} onClick={list.retry} />
      </section>
    );
  }

  if (list.status === "loading" || list.status === "idle") {
    return list.showLoading ? <Skeleton label={t("capture.pending.loading")} lines={2} /> : null;
  }

  const items = newestFirst(list.data?.items ?? []).slice(0, PENDING_LIMIT);
  if (items.length === 0) return null;

  return (
    <section aria-labelledby="pending-pages-title" data-testid="pending-pages" className="flex flex-col gap-3">
      <h2 id="pending-pages-title" className="text-xl font-semibold">
        {t("capture.pending.title")}
      </h2>
      <p className="text-base text-paper-200">{t("capture.pending.hint")}</p>
      <ul className="flex flex-col gap-3">
        {items.map((page) => {
          const photoUrl = resolveImageUrl(pages.pageImagePath(page.page_id));
          const name =
            page.page_number === null
              ? t("capture.pending.noPageNumber")
              : t("capture.pending.pageNumber", { number: formatNumber(page.page_number) });
          return (
            <li
              key={page.page_id}
              data-testid="pending-page"
              data-page-id={page.page_id}
              className="flex items-center gap-3 rounded-2xl border-2 border-night-600 p-3"
            >
              <img
                src={photoUrl}
                alt={t("capture.pending.thumbAlt", { name })}
                loading="lazy"
                className="block h-16 w-16 shrink-0 rounded-lg bg-night-700 object-cover"
              />
              <span className="min-w-0 flex-1 text-base font-semibold">{name}</span>
              <Button
                icon="retry"
                label={t("capture.pending.readAgain")}
                aria-label={t("capture.pending.readAgainPage", { name })}
                disabled={disabled}
                onClick={() => onReadAgain(page.page_id, photoUrl)}
              />
            </li>
          );
        })}
      </ul>
    </section>
  );
}
