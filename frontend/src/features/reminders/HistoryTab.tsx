import { useCallback, useEffect, useId, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { reminders } from "../../api/endpoints";
import type { ApiError } from "../../api/errors";
import type { Reminder } from "../../api/schemas";
import { Button, FOCUS_RING } from "../../components/Button";
import { Icon } from "../../components/Icon";
import { IsolatedText } from "../../components/IsolatedText";
import { RupeeText } from "../../components/RupeeText";
import { Skeleton } from "../../components/Skeleton";
import { renderErrorText } from "../../i18n/errorCatalog";
import { useLanguage } from "../../state/LanguageProvider";
import { asApiError } from "./asApiError";
import { reminderScreenPath } from "./DraftOptionsForm";

/** Reminders per history request (Requirement 13.22). */
export const HISTORY_PAGE_SIZE = 20;

type HistoryStatus = "approved" | "draft";

/** `YYYY-MM-DD` of the approval (approved) or creation (draft) timestamp. */
export function historyDate(r: Reminder): string {
  return (r.status === "approved" && r.approved_at !== null ? r.approved_at : r.created_at).slice(0, 10);
}

/**
 * Reminder history (Requirement 13.22): approved reminders and open drafts,
 * each loaded 20 at a time with "show more". A reminder is only ever
 * "approved" or "draft" here; the app has no sent state.
 */
export function HistoryTab() {
  const { t } = useLanguage();
  return (
    <div className="flex flex-col gap-6" data-history>
      <HistorySection status="approved" heading={t("reminders.history.approvedHeading")} />
      <HistorySection status="draft" heading={t("reminders.history.draftHeading")} />
    </div>
  );
}

interface PagesState {
  items: Reminder[];
  total: number | undefined;
  phase: "loading" | "idle" | "error";
  error: ApiError | undefined;
}

function useReminderPages(status: HistoryStatus) {
  const [s, setS] = useState<PagesState>({ items: [], total: undefined, phase: "loading", error: undefined });
  const ctrlRef = useRef<AbortController | null>(null);
  const load = useCallback(
    (offset: number) => {
      ctrlRef.current?.abort();
      const ctrl = new AbortController();
      ctrlRef.current = ctrl;
      setS((prev) => ({ ...prev, phase: "loading", error: undefined }));
      reminders.listReminders({ status, limit: HISTORY_PAGE_SIZE, offset }, { signal: ctrl.signal }).then(
        (page) => {
          if (ctrl.signal.aborted) return;
          setS((prev) => ({
            items: offset === 0 ? page.items : [...prev.items, ...page.items],
            total: page.total,
            phase: "idle",
            error: undefined,
          }));
        },
        (err: unknown) => {
          if (ctrl.signal.aborted) return;
          setS((prev) => ({ ...prev, phase: "error", error: asApiError(err) }));
        },
      );
    },
    [status],
  );
  useEffect(() => {
    load(0);
    return () => ctrlRef.current?.abort();
  }, [load]);
  return { ...s, load };
}

function HistorySection({ status, heading }: { status: HistoryStatus; heading: string }) {
  const { t, lang, urduDigits } = useLanguage();
  const headingId = useId();
  const { items, total, phase, error, load } = useReminderPages(status);
  const more = total !== undefined && items.length < total;
  return (
    <section className="flex flex-col gap-3" aria-labelledby={headingId} data-history-section={status}>
      <h3 id={headingId} className="text-xl font-semibold">
        {heading}
      </h3>
      {items.length > 0 && (
        <ul className="flex flex-col gap-3">
          {items.map((r) => (
            <HistoryItem key={r.reminder_id} reminder={r} />
          ))}
        </ul>
      )}
      {phase === "idle" && items.length === 0 && (
        <p className="text-base text-paper-100" data-state="empty">
          {status === "approved" ? t("reminders.history.emptyApproved") : t("reminders.history.emptyDraft")}
        </p>
      )}
      {phase === "loading" && items.length === 0 && <Skeleton label={t("reminders.history.loading")} lines={3} />}
      {phase === "error" && (
        <div role="alert" className="flex flex-col gap-3 rounded-2xl bg-night-800 p-4" data-state="error">
          <p className="flex items-start gap-2 text-base font-semibold">
            <Icon name="alert" size={24} className="mt-0.5" />
            <span>{t("reminders.history.loadFailed")}</span>
          </p>
          {error !== undefined && (
            <p className="text-base text-paper-100">{renderErrorText(error.error_code, lang, error, { urduDigits })}</p>
          )}
          <Button icon="retry" label={t("reminders.tryAgain")} onClick={() => load(items.length)} />
        </div>
      )}
      {more && phase !== "error" && (
        <Button
          icon={phase === "loading" ? "loading" : "next"}
          label={t("reminders.history.showMore")}
          aria-busy={phase === "loading"}
          disabled={phase === "loading"}
          onClick={() => load(items.length)}
        />
      )}
    </section>
  );
}

function HistoryItem({ reminder: r }: { reminder: Reminder }) {
  const { t } = useLanguage();
  const approved = r.status === "approved";
  const date = historyDate(r);
  return (
    <li data-history-item={r.reminder_id} data-status={r.status}>
      <Link
        to={reminderScreenPath(r.reminder_id)}
        className={`flex min-h-12 flex-col gap-1 rounded-2xl bg-night-800 p-4 hover:bg-night-700 ${FOCUS_RING}`}
      >
        <span className="flex flex-wrap items-center justify-between gap-2">
          <span className="text-lg font-semibold">
            <IsolatedText text={r.customer_name} />
          </span>
          <span className="flex items-center gap-2 text-base" data-status-chip={r.status}>
            <Icon name={approved ? "success" : "edit"} size={20} />
            <span>{approved ? t("reminders.history.statusApproved") : t("reminders.history.statusDraft")}</span>
          </span>
        </span>
        <span className="flex flex-wrap items-center gap-x-4 gap-y-1 text-base">
          <span>
            <span className="text-paper-200">{t("reminders.history.balanceAtTime")} </span>
            <RupeeText paisa={r.balance_paisa} balance />
          </span>
          <time dateTime={date} dir="ltr" style={{ unicodeBidi: "isolate" }} className="tabular-nums" data-date>
            {date}
          </time>
        </span>
      </Link>
    </li>
  );
}
