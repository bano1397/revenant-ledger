import { useLanguage } from "../state/LanguageProvider";
import { useOnline } from "../state/OnlineProvider";
import { Icon } from "./Icon";

/** Shown while `navigator.onLine` is false and removed in the same render it turns true (Requirements 17.6, 17.7). */
export function OfflineBanner() {
  const { online } = useOnline();
  const { t } = useLanguage();
  if (online) return null;
  return (
    <div
      role="status"
      data-testid="offline-banner"
      className="flex items-center gap-3 border-b-2 border-lantern-500 bg-night-800 px-4 py-3 text-paper-50"
    >
      <Icon name="wifi-off" className="text-lantern-300" />
      <p>{t("shell.offline")}</p>
    </div>
  );
}
