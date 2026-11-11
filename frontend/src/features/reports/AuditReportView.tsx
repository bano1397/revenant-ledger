import { useCallback, useEffect, useId, useRef, useState, type ReactNode } from "react";
import { useNavigate } from "react-router-dom";
import { imports } from "../../api/endpoints";
import { isApiError, networkError, type ApiErrorFields } from "../../api/errors";
import type { AuditReport, Duplicate, Gap, Import, Occurrence, Totals } from "../../api/schemas";
import { Button } from "../../components/Button";
import { ErrorScreen } from "../../components/ErrorScreen";
import { Field, INPUT_CLASS } from "../../components/Field";
import { Icon, type IconName } from "../../components/Icon";
import { IsolatedText } from "../../components/IsolatedText";
import { Skeleton } from "../../components/Skeleton";
import type { ErrorAction } from "../../i18n/errorActions";
import { renderErrorText } from "../../i18n/errorCatalog";
import { localiseDigits } from "../../lib/digits";
import { auditValueText, fmtNullable, type AuditNullableField } from "../../lib/fmtNullable";
import { singleFlight } from "../../lib/singleFlight";
import { useLanguage } from "../../state/LanguageProvider";
import { useOnline } from "../../state/OnlineProvider";
import type { ReviewLocationState } from "../review/ReviewPage";

/** Page statuses whose page has been read, so the Backend can have a report for it. */
export const REPORTED_PAGE_STATUSES: ReadonlySet<string> = new Set(["ready_for_review", "reviewed"]);

const EXAMPLE_DATE = "2025-11-19";
const ISO_DATE = /^(\d{4})-(\d{2})-(\d{2})$/;

/** A real calendar date written as `YYYY-MM-DD`. */
export function isIsoDate(value: string): boolean {
  const m = ISO_DATE.exec(value);
  if (!m) return false;
  const [y, mo, d] = [Number(m[1]), Number(m[2]), Number(m[3])];
  const date = new Date(Date.UTC(y, mo - 1, d));
  return date.getUTCFullYear() === y && date.getUTCMonth() === mo - 1 && date.getUTCDate() === d;
}

export type ReportState =
  | { kind: "loading" }
  | { kind: "ready"; report: AuditReport }
  | { kind: "error"; error: ApiErrorFields };

const STATUS_ICON: Record<Totals["status"], IconName> = {
  match: "success",
  mismatch: "warning",
  no_written_total: "info",
  not_read: "clock",
};

function toErrorFields(error: unknown): ApiErrorFields {
  return isApiError(error) ? error : networkError(error);
}

/** The text of one nullable audit value in the active Language; null is "not available", never zero (Requirement 15.16). */
function useAuditText() {
  const { lang, urduDigits, t } = useLanguage();
  const na = t("common.notAvailable");
  return {
    value: (field: AuditNullableField, v: number | string | null | undefined) =>
      auditValueText(field, v, lang, na, { urduDigits }),
    raw: (v: string | null | undefined) => fmtNullable(v, (s) => localiseDigits(s, lang, { urduDigits }), na),
  };
}

function Figure({ label, text, field }: { label: string; text: string; field: string }) {
  return (
    <div className="flex justify-between gap-3 rounded-lg bg-night-800 px-3 py-2" data-field={field}>
      <dt>{label}</dt>
      <dd className="font-semibold tabular-nums" style={{ unicodeBidi: "isolate" }}>
        {text}
      </dd>
    </div>
  );
}

function GapItem({ gap }: { gap: Gap }) {
  const { t, formatNumber, formatRupees } = useLanguage();
  const fmt = useAuditText();
  return (
    <li className="flex flex-col gap-1 rounded-lg bg-night-800 p-3" data-gap={gap.customer_key}>
      <IsolatedText text={gap.display_name} className="text-lg font-semibold" />
      <dl className="flex flex-col gap-1 text-base">
        <Figure label={t("reports.gapDays")} text={formatNumber(gap.gap_days)} field="gap_days" />
        <Figure label={t("reports.lastJama")} text={fmt.value("last_jama_date", gap.last_jama_date)} field="last_jama_date" />
        <Figure label={t("reports.outstanding")} text={formatRupees(gap.outstanding_paisa)} field="outstanding_paisa" />
      </dl>
    </li>
  );
}

function DuplicateItem({ dupe, onOpen }: { dupe: Duplicate; onOpen: (o: Occurrence) => void }) {
  const { t, formatNumber, formatRupees } = useLanguage();
  const fmt = useAuditText();
  return (
    <li className="flex flex-col gap-2 rounded-lg bg-night-800 p-3" data-duplicate={dupe.customer_key}>
      <IsolatedText text={dupe.customer_key} className="text-lg font-semibold" />
      <dl className="flex flex-col gap-1 text-base">
        <Figure label={t("reports.dupeAmount")} text={formatRupees(dupe.amount_paisa)} field="amount_paisa" />
        <Figure label={t("reports.dupeType")} text={t(`entryType.${dupe.type}`)} field="type" />
        <Figure label={t("reports.dupeDate")} text={fmt.raw(dupe.date)} field="date" />
      </dl>
      <ul className="flex flex-wrap gap-2">
        {dupe.occurrences.map((o) => {
          const params = { page: fmt.value("page_number", o.page_number), line: formatNumber(o.line_number) };
          return (
            <li key={o.row_id}>
              <Button
                icon="next"
                variant="secondary"
                label={t("reports.occurrence", params)}
                aria-label={t("reports.openOccurrence", params)}
                data-row-id={o.row_id}
                onClick={() => onOpen(o)}
              />
            </li>
          );
        })}
      </ul>
    </li>
  );
}

export interface AuditReportViewProps {
  /** Page number from the import record, for the heading. */
  pageNumber: number | null;
  state: ReportState;
  /** Load the page's report again (after `REPORT_NOT_AVAILABLE` or a failure). */
  onReload: () => void;
}

/**
 * One page's Audit_Report (Requirements 15.12, 15.13, 15.16, 15.17): totals
 * status as icon and text, the totals, gaps and duplicate lines. Every
 * nullable value goes through `fmtNullable`. An error such as
 * `REPORT_NOT_AVAILABLE` shows its message and no figures.
 */
export function AuditReportView({ pageNumber, state, onReload }: AuditReportViewProps) {
  const { t } = useLanguage();
  const fmt = useAuditText();
  const navigate = useNavigate();
  const shownNumber = state.kind === "ready" ? (state.report.page_number ?? pageNumber) : pageNumber;
  const headingId = useId();

  const openOccurrence = (o: Occurrence) => {
    const routeState: ReviewLocationState = { scrollToRowId: o.row_id };
    navigate(`/pages/${encodeURIComponent(o.page_id)}`, { state: routeState });
  };
  const onErrorAction = (action: ErrorAction) => {
    if (action.kind === "retry" || action.kind === "check_again") onReload();
  };

  let body: ReactNode;
  if (state.kind === "loading") {
    body = <Skeleton label={t("reports.auditLoading")} />;
  } else if (state.kind === "error") {
    body = <ErrorScreen error={state.error} screen="reports" onAction={onErrorAction} />;
  } else {
    const { report } = state;
    const { totals } = report;
    body = (
      <>
        <div className="flex flex-col gap-2">
          <h4 className="text-lg font-semibold">{t("reports.totalsTitle")}</h4>
          <p className="flex items-start gap-2 text-base font-semibold" data-totals-status={totals.status}>
            <Icon name={STATUS_ICON[totals.status]} size={24} className="mt-1 shrink-0" />
            <span>{t(`reports.totals.${totals.status}`)}</span>
          </p>
          <dl className="flex flex-col gap-1 text-base">
            <Figure label={t("reports.written")} text={fmt.value("written_total_paisa", totals.written_total_paisa)} field="written_total_paisa" />
            <Figure label={t("reports.computed")} text={fmt.value("computed_total_paisa", totals.computed_total_paisa)} field="computed_total_paisa" />
            <Figure label={t("reports.difference")} text={fmt.value("difference_paisa", totals.difference_paisa)} field="difference_paisa" />
            <Figure label={t("reports.excluded")} text={fmt.value("excluded_row_count", totals.excluded_row_count)} field="excluded_row_count" />
            <Figure label={t("reports.referenceUsed")} text={fmt.raw(report.reference_date)} field="reference_date" />
            <Figure label={t("reports.modelUsed")} text={fmt.value("model_used", report.model_used)} field="model_used" />
          </dl>
        </div>
        <div className="flex flex-col gap-2" data-section="gaps">
          <h4 className="text-lg font-semibold">{t("reports.gapsTitle")}</h4>
          {report.suspicious_gaps.length === 0 ? (
            <p className="text-base text-paper-200">{t("reports.gapsEmpty")}</p>
          ) : (
            <ul className="flex flex-col gap-2">
              {report.suspicious_gaps.map((g) => (
                <GapItem key={g.customer_key} gap={g} />
              ))}
            </ul>
          )}
        </div>
        <div className="flex flex-col gap-2" data-section="duplicates">
          <h4 className="text-lg font-semibold">{t("reports.dupesTitle")}</h4>
          {report.duplicate_lines.length === 0 ? (
            <p className="text-base text-paper-200">{t("reports.dupesEmpty")}</p>
          ) : (
            <ul className="flex flex-col gap-2">
              {report.duplicate_lines.map((d, i) => (
                <DuplicateItem key={`${d.customer_key}-${d.date}-${i}`} dupe={d} onOpen={openOccurrence} />
              ))}
            </ul>
          )}
        </div>
      </>
    );
  }
  return (
    <article
      aria-labelledby={headingId}
      className="flex flex-col gap-4 rounded-2xl border-2 border-night-600 p-4"
      data-audit-page={state.kind === "ready" ? state.report.page_id : undefined}
      data-report-state={state.kind}
    >
      <h3 id={headingId} className="text-lg font-bold">
        {t("reports.auditPage", { number: fmt.value("page_number", shownNumber) })}
      </h3>
      {body}
    </article>
  );
}

/** The read pages of an import, in import order. */
function reportedPages(record: Import): Import["pages"] {
  return record.pages.filter((p) => REPORTED_PAGE_STATUSES.has(p.status));
}

/**
 * The Audit_Reports of an import's read pages (`ready_for_review` and
 * `reviewed`) plus "refresh reports" (Requirements 15.14, 15.15). A page that
 * becomes read while the import is polled gets its report loaded then.
 */
export function AuditReports({ record }: { record: Import }) {
  const { t } = useLanguage();
  const { canMutate } = useOnline();
  const pages = reportedPages(record);
  const pageKey = pages.map((p) => p.page_id).join("\n");
  const [reports, setReports] = useState<Record<string, ReportState>>({});
  const [referenceDate, setReferenceDate] = useState("");
  const [showDateError, setShowDateError] = useState(false);
  const [refreshing, setRefreshing] = useState(false);
  const [refreshError, setRefreshError] = useState<ApiErrorFields | null>(null);
  const mounted = useRef(true);
  /** Bumped by a successful refresh so an older GET cannot overwrite the newer report. */
  const generation = useRef(0);
  const requested = useRef(new Set<string>());
  const refreshFlight = useRef(singleFlight((job: () => Promise<void>) => job()));

  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
    };
  }, []);

  const load = useCallback(async (pageId: string) => {
    const gen = generation.current;
    setReports((cur) => ({ ...cur, [pageId]: cur[pageId]?.kind === "ready" ? cur[pageId] : { kind: "loading" } }));
    let next: ReportState;
    try {
      next = { kind: "ready", report: await imports.getPageAuditReport(pageId) };
    } catch (caught) {
      next = { kind: "error", error: toErrorFields(caught) };
    }
    if (!mounted.current || gen !== generation.current) return;
    setReports((cur) => ({ ...cur, [pageId]: next }));
  }, []);

  // Load each read page's report once; new read pages (while polling) are loaded when they appear.
  useEffect(() => {
    for (const id of pageKey === "" ? [] : pageKey.split("\n")) {
      if (requested.current.has(id)) continue;
      requested.current.add(id);
      void load(id);
    }
  }, [pageKey, load]);

  const dateOk = referenceDate === "" || isIsoDate(referenceDate);
  const refresh = () =>
    refreshFlight.current(async () => {
      setShowDateError(true);
      if (!(referenceDate === "" || isIsoDate(referenceDate))) return;
      setRefreshing(true);
      setRefreshError(null);
      try {
        const result = await imports.regenerateAuditReports(record.import_id, referenceDate === "" ? undefined : referenceDate);
        if (!mounted.current) return;
        generation.current += 1;
        setReports((cur) => {
          const next = { ...cur };
          for (const report of result.reports) next[report.page_id] = { kind: "ready", report };
          return next;
        });
        for (const report of result.reports) requested.current.add(report.page_id);
        setShowDateError(false);
      } catch (caught) {
        if (!mounted.current) return;
        // The old reports stay exactly as they were (Requirement 15.15).
        setRefreshError(toErrorFields(caught));
      } finally {
        if (mounted.current) setRefreshing(false);
      }
    });

  return (
    <section aria-labelledby="audit-title" className="flex flex-col gap-4">
      <h2 id="audit-title" className="text-xl font-bold">
        {t("reports.auditTitle")}
      </h2>
      {pages.length === 0 ? (
        <p className="text-base text-paper-200" data-audit-empty="">
          {t("reports.auditNone")}
        </p>
      ) : (
        <>
          <p className="text-base text-paper-200">{t("reports.auditHint")}</p>
          <div className="flex flex-col gap-3 rounded-2xl border-2 border-night-600 p-4">
            <h3 className="text-lg font-semibold">{t("reports.refreshTitle")}</h3>
            <Field
              label={t("reports.referenceDate")}
              hint={t("reports.referenceDateHint")}
              error={showDateError && !dateOk ? t("reports.referenceDateInvalid", { example: EXAMPLE_DATE }) : undefined}
              errorLabel={t("components.errorLabel")}
            >
              {(control) => (
                <input
                  {...control}
                  type="date"
                  name="reference_date"
                  className={INPUT_CLASS}
                  value={referenceDate}
                  disabled={refreshing}
                  onChange={(e) => {
                    setReferenceDate(e.target.value);
                    setShowDateError(false);
                  }}
                />
              )}
            </Field>
            <Button
              icon="refresh"
              variant="secondary"
              label={t("reports.refresh")}
              onClick={() => void refresh()}
              disabled={refreshing || !canMutate}
              fullWidth
            />
            {refreshing && (
              <p role="status" className="flex items-center gap-2 text-base">
                <Icon name="loading" className="motion-safe:animate-spin" />
                <span>{t("reports.refreshing")}</span>
              </p>
            )}
            {refreshError !== null && !refreshing && <RefreshError error={refreshError} />}
          </div>
          {pages.map((p) => (
            <AuditReportView
              key={p.page_id}
              pageNumber={p.page_number}
              state={reports[p.page_id] ?? { kind: "loading" }}
              onReload={() => void load(p.page_id)}
            />
          ))}
        </>
      )}
    </section>
  );
}

function RefreshError({ error }: { error: ApiErrorFields }) {
  const { t, lang, urduDigits } = useLanguage();
  return (
    <div role="alert" className="flex flex-col gap-1 text-base font-semibold text-blood-300" data-refresh-error={error.error_code}>
      <p className="flex items-start gap-2">
        <Icon name="alert" size={20} className="mt-1 shrink-0" />
        <span>{renderErrorText(error.error_code, lang, error, { urduDigits })}</span>
      </p>
      <p>{t("reports.refreshFailed")}</p>
    </div>
  );
}
