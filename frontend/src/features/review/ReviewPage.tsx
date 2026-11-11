import { useCallback, useEffect, useRef, useState } from "react";
import { useLocation, useNavigate, useParams } from "react-router-dom";
import { pages, rows as rowsApi } from "../../api/endpoints";
import { isAbortError } from "../../api/client";
import { isApiError, networkError, type ApiError } from "../../api/errors";
import type { BBox, PageRow } from "../../api/schemas";
import { resolveImageUrl } from "../../api/urls";
import { Button } from "../../components/Button";
import { ErrorScreen } from "../../components/ErrorScreen";
import { Skeleton } from "../../components/Skeleton";
import type { ErrorAction } from "../../i18n/errorActions";
import { ROUTE_PATTERNS } from "../../routes";
import { useLanguage } from "../../state/LanguageProvider";
import { useReducedMotion } from "../../state/useReducedMotion";
import { useDelayedFlag } from "../../state/useRequest";
import { RecordNotFound } from "../RecordNotFound";
import { ConfirmAll } from "./ConfirmAll";
import { CustomerPanel } from "./CustomerPanel";
import { InkLayer } from "./InkLayer";
import { cardDomId } from "./PageCard";
import { ArithmeticPanel, PageFinished } from "./PageSummary";
import { PhotoZoom } from "./PhotoZoom";
import { ReviewCard } from "./ReviewCard";
import { ReviewProvider, useReview } from "./ReviewContext";
import { UnsavedEditGuard } from "./UnsavedEditGuard";
import { useInkLift, type InkLiftController } from "./useInkLift";
import { DemoSampleNote } from "../../components/DemoBadge";

/** Router state accepted by the Page Review route. */
export interface ReviewLocationState {
  /** Scroll to and focus this row's card once it is loaded (Requirement 15.17). */
  scrollToRowId?: string;
  /** Play the Ink_Lift once (set by Capture), then cleared from the history entry. */
  playInk?: boolean;
}

interface LoadState {
  loading: boolean;
  error: ApiError | undefined;
  /** True once every row of `total` has been loaded (Requirement 10.2). */
  complete: boolean;
}

function toApiError(error: unknown): ApiError {
  return isApiError(error) ? error : networkError(error);
}

/**
 * Loads `GET /pages/{id}` and every row (`limit=200`) together. A failed row
 * page keeps the rows loaded before it visible; a page-level error is shown
 * at the top with retry. Only GET requests are sent here (Requirement 10.16).
 */
function usePageLoad(): { load: LoadState; reload: () => void } {
  const { pageId, setPage, dispatch } = useReview();
  const [load, setLoad] = useState<LoadState>({ loading: true, error: undefined, complete: false });
  const ctrlRef = useRef<AbortController | null>(null);

  const reload = useCallback(() => {
    ctrlRef.current?.abort();
    const ctrl = new AbortController();
    ctrlRef.current = ctrl;
    const { signal } = ctrl;
    setLoad((s) => ({ ...s, loading: true, error: undefined }));
    void Promise.allSettled([pages.getPage(pageId, { signal }), rowsApi.loadAllRows(pageId, { signal })]).then(
      ([pageResult, rowsResult]) => {
        if (signal.aborted) return;
        let error: unknown;
        if (pageResult.status === "fulfilled") setPage(pageResult.value);
        else error = pageResult.reason;
        if (rowsResult.status === "fulfilled") {
          dispatch({ type: "loaded", rows: rowsResult.value.items, replace: true });
        } else {
          const partial = isApiError(rowsResult.reason) ? rowsResult.reason.partial : undefined;
          if (partial !== undefined && partial.length > 0) {
            dispatch({ type: "loaded", rows: partial as PageRow[], replace: false });
          }
          error ??= rowsResult.reason;
        }
        if (error !== undefined && isAbortError(error)) return;
        setLoad((s) => ({
          loading: false,
          error: error === undefined ? undefined : toApiError(error),
          complete: s.complete || rowsResult.status === "fulfilled",
        }));
      },
    );
  }, [pageId, setPage, dispatch]);

  useEffect(() => {
    reload();
    return () => ctrlRef.current?.abort();
  }, [reload]);

  return { load, reload };
}

/** Scrolls to and focuses `location.state.scrollToRowId` once its card exists. */
function useScrollToRow(rowIds: readonly string[]) {
  const location = useLocation();
  const target = (location.state as ReviewLocationState | null)?.scrollToRowId;
  const done = useRef<string | undefined>(undefined);
  useEffect(() => {
    if (target === undefined || done.current === target || !rowIds.includes(target)) return;
    const el = document.getElementById(cardDomId(target));
    if (el === null) return;
    done.current = target;
    if (typeof el.scrollIntoView === "function") el.scrollIntoView({ block: "center" });
    el.focus({ preventScroll: true });
  }, [target, rowIds]);
}

/**
 * Plays the Ink_Lift once when Capture asked for it (`playInk`) and the page
 * is `ready_for_review`, then removes `playInk` from the history entry so a
 * reload or back navigation shows the cards at rest (Requirements 9.3, 9.13).
 */
function usePlayInkOnce(ink: InkLiftController, ready: boolean, status: string | undefined) {
  const location = useLocation();
  const navigate = useNavigate();
  const state = location.state as ReviewLocationState | null;
  const wanted = state?.playInk === true;
  const handled = useRef(false);
  const { play } = ink;
  useEffect(() => {
    if (!wanted || !ready || handled.current) return;
    handled.current = true;
    if (status === "ready_for_review") play();
    const { playInk: _played, ...rest } = state ?? {};
    void navigate(location.pathname, { replace: true, state: rest });
  }, [wanted, ready, status, play, navigate, location.pathname, state]);
}

function ReviewScreen() {
  const { t, formatNumber, dir } = useLanguage();
  const navigate = useNavigate();
  const { pageId, page, rows } = useReview();
  const { load, reload } = usePageLoad();
  const showLoading = useDelayedFlag(load.loading && page === undefined && rows.length === 0);
  useScrollToRow(rows.map((r) => r.row_id));
  const reducedMotion = useReducedMotion();
  const ink = useInkLift(rows, reducedMotion, dir);
  const ready = page !== undefined && load.complete && rows.length > 0;
  usePlayInkOnce(ink, ready, page?.status);
  const bboxes = new Map<string, BBox>(rows.map((r) => [r.row_id, r.bbox]));
  const replayable = ready && (page?.status === "ready_for_review" || page?.status === "reviewed");

  if (load.error?.error_code === "PAGE_NOT_FOUND") {
    return (
      <RecordNotFound
        title={t("review.notFound.title")}
        body={t("review.notFound.body")}
        to={ROUTE_PATTERNS.capture}
        backLabel={t("review.notFound.back")}
        backIcon="camera"
      />
    );
  }

  const onAction = (action: ErrorAction) => {
    if (action.kind === "back") navigate(ROUTE_PATTERNS.capture);
    else reload();
  };

  const photoSrc = resolveImageUrl(pages.pageImagePath(pageId));
  const meta =
    page === undefined
      ? undefined
      : page.page_number === null
        ? t("review.pageMetaNoNumber", { year: page.year ?? undefined })
        : t("review.pageMeta", { page: formatNumber(page.page_number), year: page.year ?? undefined });

  const count = formatNumber(rows.length);
  const countText = load.complete
    ? rows.length === 0
      ? t("review.noLines")
      : t("review.lineCount", { count })
    : rows.length > 0
      ? t("review.lineCountPartial", { count })
      : undefined;

  return (
    <section
      className="flex flex-col gap-5"
      data-page-id={pageId}
      data-ink={ink.playing ? "playing" : "idle"}
      data-ink-plays={ink.plays}
    >
      <UnsavedEditGuard />
      <div className="flex flex-col gap-1">
        <h1 className="text-2xl font-bold">{t("shell.title.review")}</h1>
        <DemoSampleNote />
        {meta !== undefined && <p className="text-paper-200">{meta}</p>}
      </div>
      {load.error !== undefined && (
        <ErrorScreen error={load.error} screen="review" onAction={onAction} disabled={load.loading} />
      )}
      {showLoading && <Skeleton label={t("review.loading")} lines={4} />}
      {page !== undefined && (
        <PhotoZoom
          src={photoSrc}
          alt={t("review.photoAlt")}
          overlay={
            ink.playing ? (
              <InkLayer
                src={photoSrc}
                entries={ink.entries}
                bboxes={bboxes}
                measures={ink.measures}
                layerRef={ink.layerRef}
                dir={dir}
              />
            ) : undefined
          }
        />
      )}
      {replayable && (
        <div>
          <Button icon="ghost" label={t("review.inkReplay")} onClick={ink.play} data-ink-replay="true" />
        </div>
      )}
      {page?.status === "reviewed" && <PageFinished page={page} />}
      {page?.arithmetic != null && <ArithmeticPanel arithmetic={page.arithmetic} />}
      {page !== undefined && load.complete && rows.length > 0 && (
        <ConfirmAll onDone={reload} finished={page.status === "reviewed"} />
      )}
      {countText !== undefined && (
        <p role="status" data-row-count={load.complete ? "final" : "partial"} className="text-lg font-semibold">
          {countText}
        </p>
      )}
      {rows.length > 0 && (
        <ol aria-label={t("review.listLabel")} className="flex flex-col gap-4">
          {rows.map((row) => (
            <li key={row.row_id}>
              <ReviewCard
                {...ink.cardProps(row.row_id)}
                row={row}
                customerPanel={row.status === "proposed" ? <CustomerPanel row={row} /> : undefined}
              />
            </li>
          ))}
        </ol>
      )}
    </section>
  );
}

/** Page Review route `/pages/:pageId` (Requirement 10). */
export function ReviewPage() {
  const { pageId = "" } = useParams();
  return (
    <ReviewProvider key={pageId} pageId={pageId}>
      <ReviewScreen />
    </ReviewProvider>
  );
}
