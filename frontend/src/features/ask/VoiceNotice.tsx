import { useEffect, useId, useRef, type KeyboardEvent } from "react";
import { Button } from "../../components/Button";
import { Icon } from "../../components/Icon";
import { useLanguage } from "../../state/LanguageProvider";

export interface VoiceNoticeProps {
  /** "OK, listen": the caller stores acceptance and starts listening. */
  onAccept: () => void;
  /** "Not now", Escape or the backdrop: nothing starts, nothing is stored. */
  onDecline: () => void;
}

const FOCUSABLE = "button:not([disabled]), [href], input:not([disabled]), [tabindex]:not([tabindex='-1'])";

/**
 * Voice_Notice (Requirements 14.4 to 14.6, 16.9, 16.10). A modal dialog that
 * says the browser may send the speech to its own speech service. Focus moves
 * into the dialog on open and back to the opener on close; Escape declines.
 */
export function VoiceNotice({ onAccept, onDecline }: VoiceNoticeProps) {
  const { t } = useLanguage();
  const titleId = useId();
  const bodyId = useId();
  const panelRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const opener = document.activeElement instanceof HTMLElement ? document.activeElement : null;
    panelRef.current?.querySelector<HTMLElement>("[data-decline]")?.focus();
    return () => {
      if (opener?.isConnected) opener.focus();
    };
  }, []);

  const onKeyDown = (e: KeyboardEvent<HTMLDivElement>) => {
    if (e.key === "Escape") {
      e.preventDefault();
      onDecline();
      return;
    }
    if (e.key !== "Tab" || panelRef.current === null) return;
    // Keep Tab inside the dialog.
    const items = Array.from(panelRef.current.querySelectorAll<HTMLElement>(FOCUSABLE));
    if (items.length === 0) return;
    const first = items[0];
    const last = items[items.length - 1];
    if (e.shiftKey && document.activeElement === first) {
      e.preventDefault();
      last.focus();
    } else if (!e.shiftKey && document.activeElement === last) {
      e.preventDefault();
      first.focus();
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex items-end justify-center bg-black/70 p-4 sm:items-center">
      <div className="absolute inset-0" aria-hidden="true" onClick={onDecline} />
      <div
        ref={panelRef}
        role="dialog"
        aria-modal="true"
        aria-labelledby={titleId}
        aria-describedby={bodyId}
        onKeyDown={onKeyDown}
        className="relative flex w-full max-w-md flex-col gap-4 rounded-2xl border-2 border-night-600 bg-night-900 p-6 text-paper-50 shadow-xl"
      >
        <h2 id={titleId} className="flex items-center gap-2 text-xl font-bold">
          <Icon name="mic" />
          <span>{t("ask.voice.noticeTitle")}</span>
        </h2>
        <div id={bodyId} className="flex flex-col gap-2 text-base">
          <p>{t("ask.voice.noticeBody")}</p>
          <p>{t("ask.voice.noticeKeep")}</p>
        </div>
        <div className="flex flex-wrap gap-2">
          <Button icon="mic" label={t("ask.voice.accept")} variant="primary" onClick={onAccept} />
          <Button icon="reject" label={t("ask.voice.decline")} data-decline="" onClick={onDecline} />
        </div>
      </div>
    </div>
  );
}
