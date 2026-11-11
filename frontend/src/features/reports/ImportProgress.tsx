import type { Import, PageStatus } from "../../api/schemas";
import { Button } from "../../components/Button";
import { Icon } from "../../components/Icon";
import { renderErrorText } from "../../i18n/errorCatalog";
import { useLanguage } from "../../state/LanguageProvider";

const PAGE_STATUSES: readonly PageStatus[] = ["queued", "reading", "pending_read", "ready_for_review", "reviewed"];
const STILL_WORKING: ReadonlySet<PageStatus> = new Set<PageStatus>(["queued", "reading"]);

export interface ImportProgressProps {
  record: Import;
  connectionProblem: boolean;
  /** True while `POST /imports/{id}/resume` runs; "continue" stays disabled until it answers (Requirement 15.9). */
  resumeBusy: boolean;
  /** Error code of the last resume answer to show as a message, for example `IMPORT_IN_PROGRESS`. */
  resumeErrorCode: string | null;
  /** False while offline. */
  canMutate: boolean;
  onResume: () => void;
  onOpenPage: (pageId: string) => void;
}

/** Pages whose read failed and that "continue" sends again (Requirement 15.9). */
export function pagesToContinue(record: Import): Import["pages"] {
  return record.pages.filter((p) => p.status === "pending_read" && p.last_error_code !== null);
}

/**
 * Progress of one Old-Register import (Requirements 15.6 to 15.11): status,
 * progress bar, per-status counts, rejected files, pages with "open" and
 * the "continue" button.
 */
export function ImportProgress({
  record,
  connectionProblem,
  resumeBusy,
  resumeErrorCode,
  canMutate,
  onResume,
  onOpenPage,
}: ImportProgressProps) {
  const { lang, urduDigits, t, formatNumber } = useLanguage();
  const catalogText = (code: string) => renderErrorText(code, lang, {}, { urduDigits });
  const total = record.pages.length;
  const done = record.pages.filter((p) => !STILL_WORKING.has(p.status)).length;
  const percent = total === 0 ? 100 : Math.round((done / total) * 100);
  const toContinue = pagesToContinue(record);

  return (
    <section aria-labelledby="import-title" className="flex flex-col gap-4 rounded-2xl border-2 border-night-600 p-4">
      <h2 id="import-title" className="text-xl font-bold">
        {t("reports.importTitle")}
      </h2>
      <p role="status" className="flex items-center gap-2 text-base" data-import-status={record.status}>
        <Icon name={record.status === "processing" ? "loading" : record.status === "completed" ? "success" : "warning"} />
        <span>{t(`reports.status.${record.status}`)}</span>
      </p>
      <div className="flex flex-col gap-1">
        <div
          role="progressbar"
          aria-label={t("reports.progressLabel")}
          aria-valuemin={0}
          aria-valuemax={total}
          aria-valuenow={done}
          aria-valuetext={t("reports.progressText", { done: formatNumber(done), total: formatNumber(total) })}
          className="h-4 w-full overflow-hidden rounded-full bg-night-700"
        >
          <div className="h-full rounded-full bg-lantern-400" style={{ width: `${percent}%` }} />
        </div>
        <p className="text-base text-paper-200">
          {t("reports.progressText", { done: formatNumber(done), total: formatNumber(total) })}
        </p>
      </div>
      {connectionProblem && (
        <p role="alert" className="flex items-start gap-2 text-base font-semibold text-blood-300">
          <Icon name="wifi-off" size={20} className="mt-1" />
          <span>{t("reports.connectionProblem")}</span>
        </p>
      )}
      <div className="flex flex-col gap-2">
        <h3 className="text-lg font-semibold">{t("reports.countsTitle")}</h3>
        <dl className="grid grid-cols-2 gap-2 text-base">
          {PAGE_STATUSES.map((status) => (
            <div key={status} className="flex justify-between gap-2 rounded-lg bg-night-800 px-3 py-2" data-count={status}>
              <dt>{t(`reports.pageStatus.${status}`)}</dt>
              <dd className="font-semibold">{formatNumber(record.counts[status] ?? 0)}</dd>
            </div>
          ))}
        </dl>
      </div>
      {record.rejected_files.length > 0 && (
        <div className="flex flex-col gap-2">
          <h3 className="text-lg font-semibold">{t("reports.rejectedTitle")}</h3>
          <ul className="flex flex-col gap-2">
            {record.rejected_files.map((f) => (
              <li
                key={`${f.position}-${f.error_code}`}
                data-rejected-position={f.position}
                className="flex items-start gap-2 text-base"
              >
                <Icon name="alert" size={20} className="mt-1" />
                <span>
                  <span className="font-semibold">{t("reports.rejectedItem", { position: formatNumber(f.position) })}</span>
                  {": "}
                  <span>{catalogText(f.error_code)}</span>
                </span>
              </li>
            ))}
          </ul>
        </div>
      )}
      {total > 0 && (
        <div className="flex flex-col gap-2">
          <h3 className="text-lg font-semibold">{t("reports.pagesTitle")}</h3>
          <ul className="flex flex-col gap-3">
            {record.pages.map((p) => {
              const number = formatNumber(p.page_number);
              return (
                <li
                  key={p.page_id}
                  data-page-id={p.page_id}
                  className="flex flex-col gap-2 rounded-lg bg-night-800 p-3"
                >
                  <p className="flex flex-wrap items-center gap-x-3 text-base">
                    <span className="font-semibold">{t("reports.pageLabel", { number })}</span>
                    <span className="text-paper-200">{t(`reports.pageStatus.${p.status}`)}</span>
                  </p>
                  {p.status === "pending_read" && p.last_error_code !== null && (
                    <p className="flex items-start gap-2 text-base text-paper-200">
                      <Icon name="lantern" size={20} className="mt-1" />
                      <span>{catalogText(p.last_error_code)}</span>
                    </p>
                  )}
                  {p.status === "ready_for_review" && (
                    <Button icon="next" label={t("reports.openPage", { number })} onClick={() => onOpenPage(p.page_id)} />
                  )}
                </li>
              );
            })}
          </ul>
        </div>
      )}
      {toContinue.length > 0 && (
        <div className="flex flex-col gap-2">
          <Button
            icon="retry"
            variant="primary"
            label={t("reports.continue")}
            onClick={onResume}
            disabled={resumeBusy || !canMutate}
            fullWidth
          />
        </div>
      )}
      {resumeErrorCode !== null && (
        <p role="status" data-resume-error={resumeErrorCode} className="flex items-start gap-2 text-base">
          <Icon name="clock" size={20} className="mt-1" />
          <span>{catalogText(resumeErrorCode)}</span>
        </p>
      )}
    </section>
  );
}
