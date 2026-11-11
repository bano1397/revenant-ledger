import { useEffect, useState } from "react";
import { Button } from "../../components/Button";
import { Icon } from "../../components/Icon";
import { useLanguage } from "../../state/LanguageProvider";
import { useReducedMotion } from "../../state/useReducedMotion";

/** The read may take this long; the hint names it (Requirement 9.1). */
export const READ_LIMIT_SECONDS = 60;
/** After this long the "photo is safe" message joins the reading state (Requirement 9.2). */
export const PHOTO_SAFE_AFTER_MS = 20_000;

export interface ReadingStateProps {
  /** Object URL of the photo being read; omitted when it is not in memory. */
  photoUrl?: string;
  /** Aborts the running request. */
  onCancel: () => void;
}

/** True once `ms` have passed since mount; resets on remount. */
function useElapsed(ms: number): boolean {
  const [passed, setPassed] = useState(false);
  useEffect(() => {
    const timer = setTimeout(() => setPassed(true), ms);
    return () => clearTimeout(timer);
  }, [ms]);
  return passed;
}

/**
 * Shown while `POST /pages` or `POST /pages/{id}/read` runs (Requirements
 * 9.1, 9.2, 9.8, 8.13): the photo under a lantern sweep that repeats every
 * 3 s (static under Reduced_Motion), the reading text, the 60 s hint, a
 * progress indicator with Cancel, and after 20 s the "photo is safe" message.
 */
export function ReadingState({ photoUrl, onCancel }: ReadingStateProps) {
  const { t, formatNumber } = useLanguage();
  const reduced = useReducedMotion();
  const safe = useElapsed(PHOTO_SAFE_AFTER_MS);
  return (
    <section className="flex flex-col gap-4" data-testid="reading-state" aria-busy="true">
      {photoUrl !== undefined && (
        <div className="relative overflow-hidden rounded-2xl border-2 border-night-600">
          <img src={photoUrl} alt={t("capture.previewAlt")} className="block max-h-[60vh] w-full object-contain" />
          <div
            data-testid="lantern-sweep"
            data-motion={reduced ? "static" : "sweep"}
            className={`gk-decor absolute inset-0 bg-gradient-to-r from-transparent via-lantern-300/40 to-transparent ${
              reduced ? "opacity-60" : "animate-gk-sweep"
            }`}
            aria-hidden="true"
          />
        </div>
      )}
      <div role="status" className="flex flex-col gap-2 text-paper-50">
        <p className="flex items-center gap-2 text-lg font-semibold">
          <Icon name="lantern" size={28} className="text-lantern-300" />
          <span>{t("capture.reading")}</span>
        </p>
        <p className="text-base text-paper-200">
          {t("capture.readingHint", { seconds: formatNumber(READ_LIMIT_SECONDS) })}
        </p>
        {safe && (
          <p data-testid="photo-safe" className="flex items-center gap-2 text-base text-paper-100">
            <Icon name="lock" size={20} />
            <span>{t("capture.photoSafe")}</span>
          </p>
        )}
      </div>
      <progress className="h-3 w-full accent-lantern-400" aria-label={t("capture.uploading")} />
      <Button icon="stop" label={t("capture.cancel")} onClick={onCancel} fullWidth />
    </section>
  );
}
