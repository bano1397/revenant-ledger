import { ErrorArt } from "../../components/ErrorArt";
import { Icon } from "../../components/Icon";
import { useLanguage } from "../../state/LanguageProvider";

/**
 * Error_Screen for a Demo_Fixture that failed validation (Requirement 20.24).
 * It has no action of its own: the take-photo and gallery buttons above stay
 * usable, and "Try with sample page" can be pressed again.
 */
export function DemoLoadError() {
  const { t } = useLanguage();
  return (
    <section
      data-error-code="DEMO_SAMPLE_UNAVAILABLE"
      className="mx-auto flex w-full max-w-xl flex-col items-center gap-4 rounded-2xl bg-night-800 p-5 text-paper-50"
    >
      <ErrorArt kind="ghost" />
      <div role="alert" className="flex w-full flex-col gap-2">
        <p className="flex items-start gap-3 text-lg font-semibold">
          <Icon name="alert" size={28} className="mt-1" />
          <span>{t("demo.loadFailed")}</span>
        </p>
      </div>
    </section>
  );
}
