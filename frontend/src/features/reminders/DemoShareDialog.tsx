import { useEffect, useId, useRef } from "react";
import type { Reminder } from "../../api/schemas";
import { resolveImageUrl } from "../../api/urls";
import { Button } from "../../components/Button";
import { Icon } from "../../components/Icon";
import { useLanguage } from "../../state/LanguageProvider";

export interface DemoShareDialogProps {
  reminder: Reminder;
  onClose: () => void;
}

/**
 * "Send on WhatsApp" in Demo Mode (Requirement 20.22): an in-app dialog with
 * the share text, the proof image and "Demo: nothing was sent". It opens no
 * link and never calls `navigator.share`; the approved screen stays behind it.
 */
export function DemoShareDialog({ reminder, onClose }: DemoShareDialogProps) {
  const { t } = useLanguage();
  const titleId = useId();
  const dialogRef = useRef<HTMLDivElement>(null);
  const share = reminder.share;
  const text = share.share_text ?? reminder.message_text;

  useEffect(() => {
    const opener = document.activeElement instanceof HTMLElement ? document.activeElement : null;
    dialogRef.current?.querySelector<HTMLButtonElement>("[data-action='close-dialog']")?.focus();
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("keydown", onKey);
      opener?.focus();
    };
  }, [onClose]);

  return (
    <div className="fixed inset-0 z-40 flex items-end justify-center bg-ink-900/80 p-4 sm:items-center">
      <div
        ref={dialogRef}
        role="dialog"
        aria-modal="true"
        aria-labelledby={titleId}
        data-demo-share-dialog
        className="flex max-h-[90vh] w-full max-w-lg flex-col gap-4 overflow-y-auto rounded-2xl border-2 border-lantern-400 bg-night-900 p-5 text-paper-50"
      >
        <h2 id={titleId} className="text-xl font-semibold">
          {t("demo.share.title")}
        </h2>
        <p className="flex items-start gap-2 rounded-xl bg-night-800 p-3 text-lg font-semibold" data-nothing-sent>
          <Icon name="ghost" size={24} className="mt-0.5 text-lantern-300" />
          <span>{t("demo.share.nothingSent")}</span>
        </p>
        <h3 className="text-base font-semibold">{t("demo.share.textHeading")}</h3>
        <p
          dir={reminder.direction}
          lang={reminder.language === "urdu" ? "ur" : "ur-Latn"}
          className="whitespace-pre-wrap break-words rounded-xl bg-night-800 p-4 text-start text-lg"
          data-share-text
        >
          {text}
        </p>
        {share.proof_url !== null && (
          <figure className="flex flex-col gap-2">
            <figcaption className="text-base font-semibold">{t("demo.share.proofHeading")}</figcaption>
            <img
              src={resolveImageUrl(share.proof_url)}
              alt={t("reminders.draft.proofAlt")}
              className="max-h-72 w-full rounded-xl object-contain"
            />
          </figure>
        )}
        <Button icon="reject" label={t("action.close")} onClick={onClose} data-action="close-dialog" />
      </div>
    </div>
  );
}
