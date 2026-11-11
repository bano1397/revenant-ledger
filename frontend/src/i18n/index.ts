import { en as baseEn } from "./en";
import type { MessageKey } from "./keys";
import type { Language } from "./language";
import * as components from "./ns/components";
import { roman as baseRoman } from "./roman";
import { renderTemplate, type TemplateParams } from "./template";
import { ur as baseUr } from "./ur";

export type { DocLang, Language, TextDirection } from "./language";
export { LANGUAGES, dirOf, docLangOf, isLanguage } from "./language";
export type { MessageKey } from "./keys";
export type { TemplateParams } from "./template";

/**
 * Namespace modules (`./ns/<feature>.ts`), each exporting `en`, `ur` and
 * `roman`. To add a feature namespace: import it above and add it to this
 * list and to the three spreads in `messages`.
 */
export const NAMESPACES = { components } as const;

export const messages = {
  en: { ...baseEn, ...components.en },
  ur: { ...baseUr, ...components.ur },
  roman: { ...baseRoman, ...components.roman },
} as const satisfies Record<Language, Record<string, string>>;

export const MESSAGE_KEYS = Object.keys(messages.en) as MessageKey[];

/** Renders the text of `key` in `lang` with `{name}` values and optional clauses. */
export function translate(lang: Language, key: MessageKey, params?: TemplateParams): string {
  return renderTemplate(messages[lang][key], params);
}
