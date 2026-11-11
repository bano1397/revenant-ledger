import { Link } from "react-router-dom";
import { BUTTON_BASE, BUTTON_PRIMARY_SIZE, FOCUS_RING } from "../components/Button";
import { ErrorArt } from "../components/ErrorArt";
import { Icon } from "../components/Icon";
import { ROUTE_PATTERNS } from "../routes";
import { useLanguage } from "../state/LanguageProvider";

/**
 * Unknown route (Requirements 1.11, 17.2): text in the active Language and a
 * 64 px primary button to Camera/Upload `/`. It is a router link styled as a
 * button, so it navigates in-app and keeps link semantics.
 */
export function NotFoundPage() {
  const { t } = useLanguage();
  return (
    <section data-not-found="true" className="flex flex-col items-start gap-4">
      <ErrorArt kind="ghost" />
      <h1 className="text-2xl font-bold">{t("shell.notFound.title")}</h1>
      <p>{t("shell.notFound.body")}</p>
      <Link
        to={ROUTE_PATTERNS.capture}
        className={`${BUTTON_BASE} ${BUTTON_PRIMARY_SIZE} ${FOCUS_RING} bg-lantern-400 text-ink-900 hover:bg-lantern-300`}
      >
        <Icon name="camera" size={28} />
        <span>{t("shell.notFound.goHome")}</span>
      </Link>
    </section>
  );
}
