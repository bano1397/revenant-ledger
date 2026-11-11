import { Icon, type IconName } from "../../components/Icon";
import type { MessageKey } from "../../i18n";
import { useLanguage } from "../../state/LanguageProvider";

/** The four things that leave the phone, in this order (Requirement 16.12). */
const ITEMS: readonly { key: MessageKey; icon: IconName }[] = [
  { key: "privacy.item.server", icon: "refresh" },
  { key: "privacy.item.vision", icon: "camera" },
  { key: "privacy.item.whatsapp", icon: "share" },
  { key: "privacy.item.speech", icon: "mic" },
];

/** Privacy page (Requirements 16.12 to 16.14): RTL for Urdu via the Language `dir`. */
export function PrivacyPage() {
  const { t, dir, docLang } = useLanguage();
  return (
    <section dir={dir} lang={docLang} data-privacy-page="true" className="flex flex-col gap-4">
      <h1 className="text-2xl font-bold">{t("shell.title.privacy")}</h1>
      <p>{t("privacy.intro")}</p>
      <ul aria-label={t("privacy.listLabel")} className="flex flex-col gap-3">
        {ITEMS.map(({ key, icon }) => (
          <li key={key} className="flex items-start gap-3 rounded-xl bg-night-800 p-4">
            <Icon name={icon} size={24} className="mt-1" />
            <span>{t(key)}</span>
          </li>
        ))}
      </ul>
      <p className="flex items-start gap-3">
        <Icon name="lock" size={24} className="mt-1" />
        <span>{t("privacy.noTracking")}</span>
      </p>
      <p data-demo-line="true" className="flex items-start gap-3 rounded-xl border-2 border-lantern-400 p-4">
        <Icon name="ghost" size={24} className="mt-1" />
        <span>{t("privacy.demo")}</span>
      </p>
    </section>
  );
}
