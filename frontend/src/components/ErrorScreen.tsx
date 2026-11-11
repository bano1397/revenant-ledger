import { useEffect, useMemo, useState } from "react";
import type { ApiErrorFields } from "../api/errors";
import type { MessageKey } from "../i18n";
import { actionsFor, countdownStart, READER_WAIT_CODES, type ErrorAction, type Screen } from "../i18n/errorActions";
import { catalogEntry, errorDetailLine, GENERIC_ENTRY, renderErrorText } from "../i18n/errorCatalog";
import { useLanguage } from "../state/LanguageProvider";
import { Button } from "./Button";
import { ErrorArt } from "./ErrorArt";
import { Icon, type IconName } from "./Icon";

/** Label and icon of each action button (one icon per action, Requirement 6.1). */
export function actionButton(action: ErrorAction): { label: MessageKey; icon: IconName } {
  switch (action.kind) {
    case "read_again": return { label: "errorScreen.readAgain", icon: "retry" };
    case "new_photo":
      return { label: action.variant === "half_page" ? "errorScreen.newPhotoHalf" : "errorScreen.newPhoto", icon: "camera" };
    case "open_page": return { label: "errorScreen.openPage", icon: "next" };
    case "upload_duplicate": return { label: "errorScreen.uploadDuplicate", icon: "upload" };
    case "check_again": return { label: "errorScreen.checkAgain", icon: "refresh" };
    case "open_review": return { label: "errorScreen.openReview", icon: "next" };
    case "discard_and_redraft": return { label: "errorScreen.discardRedraft", icon: "remind" };
    case "open_draft": return { label: "errorScreen.openDraft", icon: "next" };
    case "retry": return { label: "errorScreen.retry", icon: "retry" };
    case "back": return { label: "errorScreen.back", icon: "back" };
    case "reject_row": return { label: "errorScreen.rejectRow", icon: "reject" };
    case "ack_total_mismatch": return { label: "errorScreen.ackTotal", icon: "confirm" };
  }
}

const WAIT_CODES: ReadonlySet<string> = new Set(READER_WAIT_CODES);

/** Whole seconds left, ticking once per second to zero. Restarts for a new error. */
function useCountdown(start: number | undefined, source: unknown): number | undefined {
  const [left, setLeft] = useState(start);
  useEffect(() => {
    setLeft(start);
    if (start === undefined) return undefined;
    const timer = setInterval(() => {
      setLeft((s) => {
        const next = s === undefined || s <= 1 ? 0 : s - 1;
        if (next === 0) clearInterval(timer);
        return next;
      });
    }, 1000);
    return () => clearInterval(timer);
  }, [start, source]);
  return left;
}

export interface ErrorScreenProps {
  /** The Api_Error to explain. */
  error: ApiErrorFields;
  /** The screen that shows the error (passed to `actionsFor`). */
  screen: Screen;
  /** Called when the shopkeeper presses an action button. Nothing happens before a press. */
  onAction: (action: ErrorAction) => void;
  /** Disables the action buttons, for example while the action runs or while offline. Not used for the countdown. */
  disabled?: boolean;
  /** Photo size limit for `IMAGE_TOO_LARGE` when the error carries none. */
  maxMb?: number;
}

/**
 * The Error_Screen (Requirement 3): catalog text in the active Language in a
 * `role="alert"` region, decorative art, a countdown for reader waits that
 * never disables "read again", the actions of `actionsFor`, and the Backend
 * English message only inside a closed `<details>`.
 */
export function ErrorScreen({ error, screen, onAction, disabled = false, maxMb }: ErrorScreenProps) {
  const { lang, urduDigits, t, formatNumber } = useLanguage();
  const entry = catalogEntry(error.error_code) ?? GENERIC_ENTRY;
  const text = renderErrorText(error.error_code, lang, { ...error, max_mb: maxMb }, { urduDigits });
  const detail = errorDetailLine(error, lang);
  const actions = useMemo(() => actionsFor(error, { screen }), [error, screen]);
  const start = WAIT_CODES.has(error.error_code) ? countdownStart(error) : undefined;
  const left = useCountdown(start, error);

  return (
    <section
      data-error-code={error.error_code}
      className="mx-auto flex w-full max-w-xl flex-col items-center gap-4 rounded-2xl bg-night-800 p-5 text-paper-50"
    >
      <ErrorArt kind={entry.icon === "lantern" || error.error_code.startsWith("READER_") ? "lantern" : "ghost"} />
      <div role="alert" className="flex w-full flex-col gap-2">
        <p className="flex items-start gap-3 text-lg font-semibold">
          <Icon name={entry.icon} size={28} className="mt-1" />
          <span>{text}</span>
        </p>
        {detail !== undefined && (
          <p lang="ur" dir="rtl" className="text-base text-paper-200">
            {detail}
          </p>
        )}
      </div>
      {left !== undefined && (
        <p role="timer" className="flex w-full items-center gap-2 text-base text-paper-200" data-countdown={left}>
          <Icon name="clock" size={20} />
          <span>
            {left > 0 ? t("errorScreen.countdown", { seconds: formatNumber(left) }) : t("errorScreen.countdownDone")}
          </span>
        </p>
      )}
      {actions.length > 0 && (
        <div className="flex w-full flex-wrap gap-3">
          {actions.map((action, i) => {
            const { label, icon } = actionButton(action);
            return (
              <Button
                key={`${action.kind}-${i}`}
                icon={icon}
                label={t(label)}
                variant={i === 0 ? "primary" : "secondary"}
                disabled={disabled}
                data-action={action.kind}
                onClick={() => onAction(action)}
              />
            );
          })}
        </div>
      )}
      {error.message !== "" && (
        <details className="w-full text-sm text-paper-200">
          <summary className="flex min-h-12 cursor-pointer items-center gap-2">
            <Icon name="info" size={20} />
            <span>{t("errorScreen.details")}</span>
          </summary>
          <p lang="en" dir="ltr" className="whitespace-pre-wrap break-words pt-2 text-start">
            {error.message}
          </p>
        </details>
      )}
    </section>
  );
}
