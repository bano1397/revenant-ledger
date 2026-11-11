import type { Notice } from "../api/schemas";
import { catalogEntry, renderErrorText } from "../i18n/errorCatalog";
import { useLanguage } from "../state/LanguageProvider";
import { Button } from "./Button";
import { Icon } from "./Icon";

export interface NoticeBannerProps {
  /** A notice from a 200 response, for example `CORRECTION_LOG_FAILED`. */
  notice: Pick<Notice, "code" | "message"> & { message_ur?: string };
  /** Called when the shopkeeper presses the dismiss button. The banner has no timer (Requirement 3.26). */
  onDismiss: () => void;
}

/**
 * A notice in a `role="status"` live region (Requirement 3.27). Known codes
 * use the catalog text; an unknown code shows the Backend `message_ur` in
 * Urdu, otherwise a generic Frontend text. It stays until dismissed.
 */
export function NoticeBanner({ notice, onDismiss }: NoticeBannerProps) {
  const { lang, urduDigits, t } = useLanguage();
  const entry = catalogEntry(notice.code);
  const urdu = notice.message_ur?.trim() ?? "";
  const text =
    entry !== undefined
      ? renderErrorText(notice.code, lang, {}, { urduDigits })
      : lang === "ur" && urdu !== ""
        ? (notice.message_ur as string)
        : t("notice.generic");

  return (
    <div
      data-notice-code={notice.code}
      className="flex w-full flex-wrap items-center gap-3 rounded-xl border-2 border-lantern-500 bg-night-800 p-3 text-paper-50"
    >
      <div role="status" className="flex min-w-0 flex-1 items-start gap-2 text-base">
        <Icon name={entry?.icon ?? "info"} size={24} className="mt-1" />
        <span>{text}</span>
      </div>
      <Button icon="dismiss" label={t("notice.dismiss")} onClick={onDismiss} />
    </div>
  );
}
