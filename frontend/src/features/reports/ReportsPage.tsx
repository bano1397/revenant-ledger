import { useCallback, useEffect, useRef, useState, type ChangeEvent, type ReactNode } from "react";
import { useNavigate } from "react-router-dom";
import { isAbortError, UPLOAD_TIMEOUT_MS } from "../../api/client";
import { imports } from "../../api/endpoints";
import { isApiError, networkError, type ApiErrorFields } from "../../api/errors";
import type { Import } from "../../api/schemas";
import { Button } from "../../components/Button";
import { ErrorScreen } from "../../components/ErrorScreen";
import { Field, INPUT_CLASS } from "../../components/Field";
import { Icon } from "../../components/Icon";
import { Skeleton } from "../../components/Skeleton";
import type { ErrorAction } from "../../i18n/errorActions";
import { singleFlight } from "../../lib/singleFlight";
import { validateYear } from "../../lib/validators";
import { useLanguage } from "../../state/LanguageProvider";
import { useOnline } from "../../state/OnlineProvider";
import { clearPendingImportFiles, peekPendingImportFiles } from "../../state/pendingImportFiles";
import { PHOTO_ACCEPT } from "../capture/CapturePage";
import { AuditReports } from "./AuditReportView";
import { ImportProgress } from "./ImportProgress";
import { getSessionImportId, setSessionImportId } from "./importSession";
import { useImportPolling } from "./useImportPolling";

const EXAMPLE_YEAR = 2015;
/** Size limit of one import, for the `IMPORT_TOO_LARGE` text (Backend: 100 MB). */
export const MAX_IMPORT_MB = 100;

export interface ReportsPageProps {
  /** What is shown below the import progress; defaults to the Audit_Reports of its read pages. */
  auditSlot?: (record: Import) => ReactNode;
}

const defaultAuditSlot = (record: Import) => <AuditReports record={record} />;
function toErrorFields(error: unknown): ApiErrorFields {
  return isApiError(error) ? error : networkError(error);
}

/**
 * Reports screen, Old-Register import part (Requirements 15.1 to 15.11,
 * 15.18). Picked files live only in this component's state (seeded once
 * from `pendingImportFiles`); the `import_id` is kept in module memory for
 * the session. No request goes to `/imports` before "start".
 */
export function ReportsPage({ auditSlot }: ReportsPageProps = {}) {
  const { t, formatNumber } = useLanguage();
  const { canMutate } = useOnline();
  const navigate = useNavigate();
  const inputRef = useRef<HTMLInputElement>(null);
  const [files, setFiles] = useState<File[]>(peekPendingImportFiles);
  const [year, setYear] = useState("");
  const [showYearError, setShowYearError] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [createError, setCreateError] = useState<ApiErrorFields | null>(null);
  const [sessionId, setSessionId] = useState<string | null>(getSessionImportId);
  const [loadError, setLoadError] = useState<ApiErrorFields | null>(null);
  const [resumeBusy, setResumeBusy] = useState(false);
  const [resumeErrorCode, setResumeErrorCode] = useState<string | null>(null);
  const { record, connectionProblem, replace } = useImportPolling();
  const abortRef = useRef<AbortController | null>(null);
  const mounted = useRef(true);
  const startFlight = useRef(singleFlight((job: () => Promise<void>) => job()));
  const resumeFlight = useRef(singleFlight((job: () => Promise<void>) => job()));

  // The hand-off is consumed once; the files now live in this screen's state.
  useEffect(() => {
    clearPendingImportFiles();
  }, []);

  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
      abortRef.current?.abort();
    };
  }, []);

  // An import from earlier in this session: load it once, then the hook polls while it runs.
  const loadSession = useCallback(
    async (signal?: AbortSignal) => {
      const id = getSessionImportId();
      if (id === null) return;
      setLoadError(null);
      try {
        const next = await imports.getImport(id, { signal });
        if (signal?.aborted) return;
        replace(next);
      } catch (caught) {
        if (isAbortError(caught) || signal?.aborted) return;
        setLoadError(toErrorFields(caught));
      }
    },
    [replace],
  );

  useEffect(() => {
    if (getSessionImportId() === null) return undefined;
    const controller = new AbortController();
    void loadSession(controller.signal);
    return () => controller.abort();
  }, [loadSession]);

  const yearCheck = validateYear(year);

  const start = () =>
    startFlight.current(async () => {
      setShowYearError(true);
      const y = validateYear(year);
      if (files.length === 0 || !y.ok) return;
      const controller = new AbortController();
      abortRef.current = controller;
      setCreateError(null);
      setUploading(true);
      try {
        const created = await imports.createImport(
          { files, year: y.value !== undefined ? String(y.value) : undefined },
          { signal: controller.signal },
        );
        if (!mounted.current) return;
        setSessionImportId(created.import_id);
        setSessionId(created.import_id);
        setLoadError(null);
        setResumeErrorCode(null);
        replace(created);
        setFiles([]);
        setShowYearError(false);
      } catch (caught) {
        if (!mounted.current || isAbortError(caught)) return;
        // TOO_MANY_PAGES, IMPORT_TOO_LARGE and network failures keep every file (Requirements 15.4, 15.5).
        setCreateError(toErrorFields(caught));
      } finally {
        if (abortRef.current === controller) abortRef.current = null;
        if (mounted.current) setUploading(false);
      }
    });

  const resume = () =>
    resumeFlight.current(async () => {
      if (record === null) return;
      setResumeBusy(true);
      setResumeErrorCode(null);
      try {
        const next = await imports.resumeImport(record.import_id);
        if (!mounted.current) return;
        replace(next);
      } catch (caught) {
        if (!mounted.current) return;
        // IMPORT_IN_PROGRESS: show its message; the polling chain keeps running (Requirement 15.10).
        setResumeErrorCode(toErrorFields(caught).error_code);
      } finally {
        if (mounted.current) setResumeBusy(false);
      }
    });

  const onPick = (event: ChangeEvent<HTMLInputElement>) => {
    const picked = Array.from(event.target.files ?? []);
    // Clear the input so picking the same files again still fires `change`.
    event.target.value = "";
    if (picked.length === 0) return;
    setCreateError(null);
    setFiles((current) => [...current, ...picked]);
  };

  const removeFile = (index: number) => {
    setCreateError(null);
    setFiles((current) => current.filter((_, i) => i !== index));
  };

  const onCreateErrorAction = (action: ErrorAction) => {
    if (action.kind === "retry") void start();
    else if (action.kind === "new_photo") inputRef.current?.click();
    else setCreateError(null);
  };

  const onLoadErrorAction = (action: ErrorAction) => {
    if (action.kind === "retry" || action.kind === "check_again") {
      void loadSession();
      return;
    }
    // IMPORT_NOT_FOUND and similar: forget the import and show the empty state.
    setSessionImportId(null);
    setSessionId(null);
    setLoadError(null);
  };

  const openPage = (pageId: string) => navigate(`/pages/${encodeURIComponent(pageId)}`);

  const noImport = sessionId === null && record === null;
  const loadingSession = sessionId !== null && record === null && loadError === null;

  return (
    <div className="flex flex-col gap-6">
      <h1 className="text-2xl font-bold">{t("shell.title.reports")}</h1>
      {noImport && files.length === 0 && (
        <div className="flex flex-col gap-2 rounded-2xl border-2 border-dashed border-night-600 p-4" data-empty-state="">
          <p className="flex items-center gap-2 text-lg font-semibold">
            <Icon name="ghost" />
            <span>{t("reports.emptyTitle")}</span>
          </p>
          <p className="text-base text-paper-200">{t("reports.emptyHint")}</p>
        </div>
      )}
      <input
        ref={inputRef}
        type="file"
        accept={PHOTO_ACCEPT}
        multiple
        className="hidden"
        tabIndex={-1}
        aria-hidden="true"
        data-testid="import-input"
        onChange={onPick}
      />
      <Button
        icon="upload"
        variant={files.length === 0 ? "primary" : "secondary"}
        label={t("reports.upload")}
        onClick={() => inputRef.current?.click()}
        disabled={uploading}
        fullWidth
      />
      {files.length > 0 && (
        <section aria-labelledby="chosen-title" className="flex flex-col gap-4 rounded-2xl border-2 border-night-600 p-4">
          <h2 id="chosen-title" className="text-lg font-semibold">
            {t("reports.chosen", { count: formatNumber(files.length) })}
          </h2>
          <ul className="flex flex-col gap-2">
            {files.map((file, i) => {
              const position = formatNumber(i + 1);
              return (
                <li key={`${i}-${file.name}`} className="flex items-center justify-between gap-3 text-base">
                  <span className="min-w-0 break-words" dir="auto">
                    {t("reports.fileItem", { position, name: file.name })}
                  </span>
                  <Button
                    icon="reject"
                    iconOnly
                    label={t("reports.remove", { position })}
                    onClick={() => removeFile(i)}
                    disabled={uploading}
                  />
                </li>
              );
            })}
          </ul>
          <Field
            label={t("reports.year")}
            hint={t("reports.yearHint", { year: formatNumber(EXAMPLE_YEAR) })}
            error={showYearError && !yearCheck.ok ? t(yearCheck.message.key, yearCheck.message.params) : undefined}
            errorLabel={t("components.errorLabel")}
          >
            {(control) => (
              <input
                {...control}
                name="year"
                inputMode="numeric"
                autoComplete="off"
                className={INPUT_CLASS}
                value={year}
                disabled={uploading}
                onChange={(e) => setYear(e.target.value)}
              />
            )}
          </Field>
          <Button
            icon="next"
            variant="primary"
            label={t("reports.start")}
            onClick={() => void start()}
            disabled={uploading || !canMutate || (showYearError && !yearCheck.ok)}
            fullWidth
          />
          {uploading && (
            <p role="status" className="flex items-center gap-2 text-base">
              <Icon name="loading" className="motion-safe:animate-spin" />
              <span>{t("reports.sending", { seconds: formatNumber(UPLOAD_TIMEOUT_MS / 1000) })}</span>
            </p>
          )}
        </section>
      )}
      {createError !== null && !uploading && (
        <ErrorScreen
          error={createError}
          screen="reports"
          onAction={onCreateErrorAction}
          disabled={!canMutate}
          maxMb={MAX_IMPORT_MB}
        />
      )}
      {loadingSession && (
        <Skeleton label={t("reports.loading")} />
      )}
      {loadError !== null && <ErrorScreen error={loadError} screen="reports" onAction={onLoadErrorAction} />}
      {record !== null && (
        <>
          <ImportProgress
            record={record}
            connectionProblem={connectionProblem}
            resumeBusy={resumeBusy}
            resumeErrorCode={resumeErrorCode}
            canMutate={canMutate}
            onResume={() => void resume()}
            onOpenPage={openPage}
          />
          {(auditSlot ?? defaultAuditSlot)(record)}
        </>
      )}
    </div>
  );
}
