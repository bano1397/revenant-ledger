import { useCallback, useEffect, useRef, useState, type ChangeEvent } from "react";
import { useNavigate } from "react-router-dom";
import { isAbortError } from "../../api/client";
import { pages } from "../../api/endpoints";
import { ApiError, isApiError, networkError, type ApiErrorFields } from "../../api/errors";
import type { PageWithRows } from "../../api/schemas";
import { Button } from "../../components/Button";
import { ErrorScreen } from "../../components/ErrorScreen";
import { Field, INPUT_CLASS } from "../../components/Field";
import { actionsFor, type ErrorAction } from "../../i18n/errorActions";
import { MAX_PHOTO_MB } from "../../i18n/errorCatalog";
import { singleFlight } from "../../lib/singleFlight";
import { ROUTE_PATTERNS } from "../../routes";
import { PHOTO_TYPES, validatePageNumber, validatePhoto, validateYear } from "../../lib/validators";
import { useDemo } from "../../state/DemoProvider";
import { useLanguage } from "../../state/LanguageProvider";
import { useObjectUrl } from "../../state/useObjectUrl";
import { useOnline } from "../../state/OnlineProvider";
import { clearPendingImportFiles, setPendingImportFiles } from "../../state/pendingImportFiles";
import { PendingPages } from "./PendingPages";
import { DemoLoadError } from "./DemoLoadError";
import { ReadingState } from "./ReadingState";

export const PHOTO_ACCEPT = PHOTO_TYPES.join(",");
const EXAMPLE_YEAR = 2025;

/** Router state that tells Page Review to play the Ink_Lift_Animation once (Requirement 8.7). */
export interface ReviewEntryState {
  playInk: true;
}

type Phase = "idle" | "uploading";
/** `photoUrl`: the stored page's image, shown in the reading state when no photo was picked here. */
type Job = { kind: "upload"; allowDuplicate?: boolean } | { kind: "read"; pageId: string; photoUrl?: string };

/** A failure the Error_Screen can explain; anything unknown becomes NETWORK_ERROR. */
function toErrorFields(error: unknown): ApiErrorFields {
  return isApiError(error) ? error : networkError(error);
}

/**
 * Camera/Upload screen (Requirements 8.1 to 8.15, 17.8).
 * State: idle -> picked -> uploading -> (navigate | error). The photo lives
 * only in this component's state; leaving the screen drops it and
 * `useObjectUrl` revokes the preview URL. Two or more gallery files go to
 * the in-memory `pendingImportFiles` holder for the Old-Register import.
 */
export function CapturePage() {
  const { t, formatNumber } = useLanguage();
  const { canMutate } = useOnline();
  const navigate = useNavigate();
  const demo = useDemo();
  const inputRef = useRef<HTMLInputElement>(null);
  const [file, setFile] = useState<File | null>(null);
  const [year, setYear] = useState("");
  const [pageNumber, setPageNumber] = useState("");
  const [showFieldErrors, setShowFieldErrors] = useState(false);
  const [phase, setPhase] = useState<Phase>("idle");
  const [error, setError] = useState<ApiErrorFields | null>(null);
  const [readingPhotoUrl, setReadingPhotoUrl] = useState<string | undefined>(undefined);
  /** Number of files handed to the Old-Register import, while its offer is shown. */
  const [multiCount, setMultiCount] = useState(0);
  const abortRef = useRef<AbortController | null>(null);
  const flight = useRef(singleFlight((job: () => Promise<void>) => job()));
  const previewUrl = useObjectUrl(file);

  /** True while this screen put files in the holder that the Old-Register import has not taken. */
  const holdsFiles = useRef(false);

  // Leaving the screen aborts a running request; the File goes with the state.
  // Files offered to the Old-Register import are dropped unless the shopkeeper went there.
  useEffect(
    () => () => {
      abortRef.current?.abort();
      if (holdsFiles.current) clearPendingImportFiles();
    },
    [],
  );

  const yearCheck = validateYear(year);
  const pageCheck = validatePageNumber(pageNumber);

  const openPicker = (camera: boolean) => {
    const input = inputRef.current;
    if (input === null) return;
    // The camera takes one photo; only the gallery may pick several (Requirement 8.11).
    input.multiple = !camera;
    if (camera) input.setAttribute("capture", "environment");
    else input.removeAttribute("capture");
    input.click();
  };

  function dismissMulti() {
    clearPendingImportFiles();
    holdsFiles.current = false;
    setMultiCount(0);
  }

  const onPick = (event: ChangeEvent<HTMLInputElement>) => {
    const all = Array.from(event.target.files ?? []);
    // Clear the input so picking the same file again still fires `change`.
    event.target.value = "";
    if (all.length >= 2) {
      // Several pages: offer the Old-Register import, upload nothing here (Requirement 8.11).
      setPendingImportFiles(all);
      holdsFiles.current = true;
      setError(null);
      setMultiCount(all.length);
      return;
    }
    const picked = all[0];
    if (picked === undefined) return;
    if (holdsFiles.current) dismissMulti();
    const check = validatePhoto(picked);
    setError(null);
    if (!check.ok) {
      // The rejected file is discarded; year and page number stay as typed (Requirement 8.6).
      setFile(null);
      setError(new ApiError({ error_code: check.code, message: "" }));
      return;
    }
    setFile(picked);
  };

  const runJob = useCallback(
    (job: Job) =>
      flight.current(async () => {
        if (job.kind === "upload" && file === null) return;
        const controller = new AbortController();
        abortRef.current = controller;
        setError(null);
        setReadingPhotoUrl(job.kind === "read" ? job.photoUrl : undefined);
        setPhase("uploading");
        try {
          let page: PageWithRows;
          if (job.kind === "read") {
            page = await pages.readPage(job.pageId, { signal: controller.signal });
          } else {
            const y = validateYear(year);
            const n = validatePageNumber(pageNumber);
            page = await pages.uploadPage(
              {
                file: file as File,
                year: y.ok && y.value !== undefined ? String(y.value) : undefined,
                pageNumber: n.ok && n.value !== undefined ? String(n.value) : undefined,
                allowDuplicate: job.allowDuplicate,
              },
              { signal: controller.signal },
            );
          }
          if (controller.signal.aborted) return;
          const state: ReviewEntryState = { playInk: true };
          navigate(`/pages/${encodeURIComponent(page.page_id)}`, { state });
        } catch (caught) {
          // Cancel: back to the preview with the photo and inputs unchanged (Requirement 8.14).
          if (isAbortError(caught) || controller.signal.aborted) {
            if (abortRef.current === controller) setPhase("idle");
            return;
          }
          // An error with `page_id` makes ErrorScreen offer "read again" (Requirement 8.8);
          // without it the photo stays in memory for "try again" (Requirement 8.15).
          setError(toErrorFields(caught));
          setPhase("idle");
        } finally {
          if (abortRef.current === controller) abortRef.current = null;
        }
      }),
    [file, year, pageNumber, navigate],
  );

  const onRead = () => {
    setShowFieldErrors(true);
    if (file === null || !yearCheck.ok || !pageCheck.ok) return;
    void runJob({ kind: "upload" });
  };

  const onCancel = () => {
    abortRef.current?.abort();
    setPhase("idle");
  };

  const onErrorAction = (action: ErrorAction) => {
    switch (action.kind) {
      case "read_again":
        void runJob({ kind: "read", pageId: action.pageId });
        return;
      case "retry":
        void runJob({ kind: "upload" });
        return;
      case "upload_duplicate":
        void runJob({ kind: "upload", allowDuplicate: true });
        return;
      case "new_photo":
        openPicker(false);
        return;
      case "open_page":
      case "open_review":
        if (action.pageId !== undefined) navigate(`/pages/${encodeURIComponent(action.pageId)}`);
        return;
      default:
        setError(null);
    }
  };

  const onReadPending = (pageId: string, photoUrl: string) => {
    // A stored page needs no photo, so the picked one stays as it is.
    void runJob({ kind: "read", pageId, photoUrl });
  };

  const openOldRegister = () => {
    holdsFiles.current = false;
    navigate(ROUTE_PATTERNS.reports);
  };

  /** "Try with sample page": Demo Mode on, then the sample page with the Ink_Lift (Requirements 20.1, 20.2). */
  const onTrySample = () => {
    const pageId = demo.enter();
    if (pageId === null) return;
    const state: ReviewEntryState = { playInk: true };
    navigate(`/pages/${encodeURIComponent(pageId)}`, { state });
  };
  const uploading = phase === "uploading";
  // While an error offers its own action ("try again", "read again"), that action is the only way to send again.
  const errorHasActions = error !== null && actionsFor(error, { screen: "capture" }).length > 0;
  const showReadButton = file !== null && !uploading && !errorHasActions;
  const fieldsInvalid = !yearCheck.ok || !pageCheck.ok;

  return (
    <div className="flex flex-col gap-6">
      <h1 className="text-2xl font-bold">{t("shell.title.capture")}</h1>
      <p className="text-base text-paper-200">{t("capture.intro")}</p>

      <input
        ref={inputRef}
        type="file"
        accept={PHOTO_ACCEPT}
        className="hidden"
        tabIndex={-1}
        aria-hidden="true"
        data-testid="photo-input"
        onChange={onPick}
      />

      {uploading ? (
        <ReadingState photoUrl={readingPhotoUrl ?? previewUrl} onCancel={onCancel} />
      ) : (
        <>
          <div className="flex flex-col gap-3 sm:flex-row">
            <Button
              icon="camera"
              variant="primary"
              label={t("capture.takePhoto")}
              onClick={() => openPicker(true)}
              fullWidth
            />
            <Button icon="upload" label={t("capture.chooseGallery")} onClick={() => openPicker(false)} fullWidth />
          </div>

          {multiCount > 0 && (
            <section
              aria-labelledby="multi-offer-title"
              data-testid="multi-offer"
              className="flex flex-col gap-3 rounded-2xl border-2 border-lantern-400 p-4"
            >
              <h2 id="multi-offer-title" className="text-xl font-semibold">
                {t("capture.multi.title", { count: formatNumber(multiCount) })}
              </h2>
              <p className="text-base text-paper-200">{t("capture.multi.body")}</p>
              <div className="flex flex-col gap-3 sm:flex-row">
                <Button
                  icon="reports"
                  variant="primary"
                  label={t("capture.multi.open")}
                  onClick={openOldRegister}
                  fullWidth
                />
                <Button icon="reject" label={t("capture.multi.cancel")} onClick={dismissMulti} fullWidth />
              </div>
            </section>
          )}

          {previewUrl !== undefined && (
            <figure className="flex flex-col gap-2">
              <img
                src={previewUrl}
                alt={t("capture.previewAlt")}
                className="block max-h-[60vh] w-full rounded-2xl border-2 border-night-600 object-contain"
              />
              <figcaption className="text-sm text-paper-200">{t("capture.replaceHint")}</figcaption>
            </figure>
          )}
        </>
      )}

      <Button icon="ghost" label={t("demo.trySample")} onClick={onTrySample} data-action="try-sample" fullWidth />
      {demo.failed && !demo.on && <DemoLoadError />}
      {error !== null && !uploading && (
        <ErrorScreen
          error={error}
          screen="capture"
          onAction={onErrorAction}
          disabled={!canMutate}
          maxMb={MAX_PHOTO_MB}
        />
      )}

      <fieldset className="flex flex-col gap-4 rounded-2xl border-2 border-night-600 p-4">
        <legend className="px-2 text-base font-semibold">{t("capture.details")}</legend>
        <Field
          label={t("capture.year")}
          hint={t("capture.yearHint", { year: formatNumber(EXAMPLE_YEAR) })}
          error={showFieldErrors && !yearCheck.ok ? t(yearCheck.message.key, yearCheck.message.params) : undefined}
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
        <Field
          label={t("capture.pageNumber")}
          hint={t("capture.pageNumberHint")}
          error={showFieldErrors && !pageCheck.ok ? t(pageCheck.message.key, pageCheck.message.params) : undefined}
          errorLabel={t("components.errorLabel")}
        >
          {(control) => (
            <input
              {...control}
              name="page_number"
              inputMode="numeric"
              autoComplete="off"
              className={INPUT_CLASS}
              value={pageNumber}
              disabled={uploading}
              onChange={(e) => setPageNumber(e.target.value)}
            />
          )}
        </Field>
      </fieldset>

      {showReadButton && (
        <Button
          icon="next"
          variant="primary"
          label={t("capture.readPage")}
          onClick={onRead}
          disabled={!canMutate || uploading || (showFieldErrors && fieldsInvalid)}
          fullWidth
        />
      )}

      <PendingPages onReadAgain={onReadPending} disabled={!canMutate || uploading} />
    </div>
  );
}
