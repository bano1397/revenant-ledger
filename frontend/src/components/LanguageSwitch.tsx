import { docLangOf, LANGUAGES, type Language, type MessageKey } from "../i18n";
import { useLanguage } from "../state/LanguageProvider";
import { FOCUS_RING } from "./Button";
import { Icon } from "./Icon";

const LABEL_KEY: Record<Language, MessageKey> = {
  ur: "lang.ur",
  roman: "lang.roman",
  en: "lang.en",
};

/**
 * Three choices, each labelled in its own script and marked with its own
 * `lang` so screen readers pronounce it correctly (Requirements 4.1, 4.2).
 */
export function LanguageSwitch() {
  const { lang, setLanguage, t } = useLanguage();
  return (
    <div role="group" aria-label={t("lang.switch")} className="flex flex-wrap items-center gap-2">
      <Icon name="language" size={20} className="text-paper-100" />
      {LANGUAGES.map((choice) => {
        const selected = choice === lang;
        return (
          <button
            key={choice}
            type="button"
            lang={docLangOf(choice)}
            aria-pressed={selected}
            onClick={() => setLanguage(choice)}
            className={[
              "min-h-12 min-w-12 rounded-lg border-2 px-3 text-sm font-semibold",
              selected
                ? "border-lantern-300 bg-lantern-400 text-ink-900"
                : "border-night-600 bg-night-800 text-paper-50 hover:bg-night-700",
              FOCUS_RING,
            ].join(" ")}
          >
            {t(LABEL_KEY[choice])}
          </button>
        );
      })}
    </div>
  );
}
