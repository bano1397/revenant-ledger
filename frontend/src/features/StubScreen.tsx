import type { MessageKey } from "../i18n";
import { useLanguage } from "../state/LanguageProvider";

/** Placeholder screen used by route stubs until each feature task replaces it. */
export function StubScreen({ titleKey }: { titleKey: MessageKey }) {
  const { t } = useLanguage();
  return <h1 className="text-2xl font-bold">{t(titleKey)}</h1>;
}
