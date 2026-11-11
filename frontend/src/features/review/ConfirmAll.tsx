import { useEffect, useId, useRef, useState } from "react";
import { isAbortError } from "../../api/client";
import { rows as rowsApi } from "../../api/endpoints";
import { isApiError, networkError, type ApiError } from "../../api/errors";
import { Button, FOCUS_RING } from "../../components/Button";
import { ErrorScreen } from "../../components/ErrorScreen";
import { Icon } from "../../components/Icon";
import { RupeeText } from "../../components/RupeeText";
import type { ErrorAction } from "../../i18n/errorActions";
import { renderErrorText } from "../../i18n/errorCatalog";
import { buildConfirmAllBody, eligibleCount } from "../../lib/requestBuilders";
import { useLanguage } from "../../state/LanguageProvider";
import { useOnline } from "../../state/OnlineProvider";
import { useReview } from "./ReviewContext";

/** One skipped row of a confirm-all result, with its line number captured at answer time. */
interface SkippedLine {
  rowId: string;
  lineNumber: number | undefined;
  reason: string;
}

type Phase =
  | { kind: "idle" }
  /** The confirmation step stating the eligible count (Requirement 10.28). */
  | { kind: "asking"; count: number }
  /** `TOTAL_MISMATCH_UNACKNOWLEDGED`: unticked checkbox, then confirm (Requirement 3.25). */
  | { kind: "mismatch"; ticked: boolean }
  | { kind: "failed"; error: ApiError; acknowledged: boolean }
  | { kind: "done"; confirmedCount: number; skipped: SkippedLine[] };

export interface ConfirmAllProps {
  /** Reload rows and page after a 200, so cards and counts reflect the Backend. */
  onDone: () => void;
  /** The page is `reviewed`: hide the button, keep a result that is shown. */
  finished: boolean;
}

/**
 * "Confirm all clearly read lines" (Requirements 10.27 to 10.30, 3.25):
 * eligible count, explicit confirmation step, the mismatch acknowledgement
 * and the result with each skipped line's reason.
 */
export function ConfirmAll({ onDone, finished }: ConfirmAllProps) {
  const { t, lang, urduDigits, formatNumber } = useLanguage();
  const { canMutate } = useOnline();
  const { pageId, page, rows } = useReview();
  const [phase, setPhase] = useState<Phase>({ kind: "idle" });
  const [sending, setSending] = useState(false);
  const ctrl = useRef<AbortController | null>(null);
  const inFlight = useRef(false);
  const checkboxId = useId();
  const count = eligibleCount(rows);
  const zero = count === 0;

  useEffect(() => () => ctrl.current?.abort(), []);

  const send = async (acknowledged: boolean) => {
    if (inFlight.current) return;
    inFlight.current = true;
    const controller = new AbortController();
    ctrl.current = controller;
    setSending(true);
    try {
      const res = await rowsApi.confirmAll(pageId, buildConfirmAllBody(acknowledged), { signal: controller.signal });
      if (controller.signal.aborted) return;
      const lineOf = new Map(rows.map((r) => [r.row_id, r.line_number]));
      setPhase({
        kind: "done",
        confirmedCount: res.confirmed_count,
        skipped: res.skipped.map((s) => ({ rowId: s.row_id, lineNumber: lineOf.get(s.row_id), reason: s.reason })),
      });
      onDone();
    } catch (error) {
      if (controller.signal.aborted || isAbortError(error)) return;
      const apiError = isApiError(error) ? error : networkError(error);
      if (apiError.error_code === "TOTAL_MISMATCH_UNACKNOWLEDGED") setPhase({ kind: "mismatch", ticked: false });
      else setPhase({ kind: "failed", error: apiError, acknowledged });
    } finally {
      inFlight.current = false;
      if (!controller.signal.aborted) setSending(false);
    }
  };

  const onErrorAction = (action: ErrorAction) => {
    if (phase.kind !== "failed") return;
    if (action.kind === "retry") void send(phase.acknowledged);
    else setPhase({ kind: "idle" });
  };

  const locked = sending || !canMutate;
  const difference = page?.arithmetic?.difference_paisa;

  return (
    <section data-confirm-all={phase.kind} className="flex flex-col gap-3">
      {!finished && phase.kind !== "asking" && phase.kind !== "mismatch" && (
        <div className="flex flex-col gap-2">
          <Button
            icon="confirm"
            variant="primary"
            fullWidth
            label={t("review.confirmAll.button", { count: formatNumber(count) })}
            disabled={zero || locked}
            aria-describedby={zero ? `${checkboxId}-none` : undefined}
            onClick={() => setPhase({ kind: "asking", count })}
            data-confirm-all-button="true"
          />
          {zero && (
            <p id={`${checkboxId}-none`} data-confirm-all-none="true" className="text-paper-200">
              {t("review.confirmAll.none")}
            </p>
          )}
        </div>
      )}

      {phase.kind === "asking" && (
        <div
          role="group"
          aria-labelledby={`${checkboxId}-q`}
          data-confirm-all-step="true"
          className="flex flex-col gap-3 rounded-2xl border-2 border-lantern-400 bg-night-800 p-4"
        >
          <p id={`${checkboxId}-q`} className="text-lg font-bold">
            {t("review.confirmAll.question", { count: formatNumber(phase.count) })}
          </p>
          <p className="text-paper-200">{t("review.confirmAll.questionBody")}</p>
          <div className="flex flex-wrap gap-3">
            <Button
              icon="confirm"
              variant="primary"
              label={t("review.confirmAll.accept", { count: formatNumber(phase.count) })}
              disabled={locked}
              onClick={() => void send(false)}
            />
            <Button
              icon="back"
              label={t("review.confirmAll.cancel")}
              disabled={sending}
              onClick={() => setPhase({ kind: "idle" })}
            />
          </div>
        </div>
      )}

      {phase.kind === "mismatch" && (
        <div
          role="alert"
          data-confirm-all-mismatch="true"
          className="flex flex-col gap-3 rounded-2xl border-2 border-lantern-400 bg-night-800 p-4"
        >
          <p className="flex items-start gap-2 text-lg font-semibold">
            <Icon name="warning" />
            <span>{renderErrorText("TOTAL_MISMATCH_UNACKNOWLEDGED", lang, {}, { urduDigits })}</span>
          </p>
          {difference !== undefined && (
            <p data-mismatch-difference="true">
              {t("review.confirmAll.differenceLabel")}: <RupeeText paisa={Math.abs(difference)} />
            </p>
          )}
          <label htmlFor={checkboxId} className="flex min-h-12 cursor-pointer items-center gap-3">
            <input
              id={checkboxId}
              type="checkbox"
              className={`size-6 shrink-0 accent-lantern-400 ${FOCUS_RING}`}
              checked={phase.ticked}
              disabled={sending}
              onChange={(e) => setPhase({ kind: "mismatch", ticked: e.currentTarget.checked })}
            />
            <span>{t("review.confirmAll.ackLabel")}</span>
          </label>
          <div className="flex flex-wrap gap-3">
            <Button
              icon="confirm"
              variant="primary"
              label={t("review.confirmAll.ackConfirm")}
              disabled={!phase.ticked || locked}
              onClick={() => {
                if (phase.ticked) void send(true);
              }}
            />
            <Button
              icon="back"
              label={t("review.confirmAll.cancel")}
              disabled={sending}
              onClick={() => setPhase({ kind: "idle" })}
            />
          </div>
        </div>
      )}

      {phase.kind === "failed" && (
        <ErrorScreen error={phase.error} screen="review" onAction={onErrorAction} disabled={locked} />
      )}

      {phase.kind === "done" && (
        <div role="status" data-confirm-all-result="true" className="flex flex-col gap-2 rounded-2xl bg-night-800 p-4">
          <p className="flex items-center gap-2 text-lg font-semibold">
            <Icon name="success" />
            <span>{t("review.confirmAll.result", { count: formatNumber(phase.confirmedCount) })}</span>
          </p>
          {phase.skipped.length > 0 && (
            <>
              <p>{t("review.confirmAll.skippedTitle")}</p>
              <ul className="flex flex-col gap-2">
                {phase.skipped.map((s) => (
                  <li key={s.rowId} data-skipped-row={s.rowId} data-reason={s.reason} className="flex items-start gap-2">
                    <Icon name="alert" size={20} />
                    <span>
                      {s.lineNumber !== undefined && (
                        <span className="font-semibold">{t("review.line", { n: formatNumber(s.lineNumber) })}: </span>
                      )}
                      {renderErrorText(s.reason, lang, {}, { urduDigits })}
                    </span>
                  </li>
                ))}
              </ul>
            </>
          )}
        </div>
      )}
    </section>
  );
}
