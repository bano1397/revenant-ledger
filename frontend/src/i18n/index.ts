import { en as baseEn } from "./en";
import type { MessageKey } from "./keys";
import type { Language } from "./language";
import * as ask from "./ns/ask";
import * as capture from "./ns/capture";
import * as components from "./ns/components";
import * as customers from "./ns/customers";
import * as demo from "./ns/demo";
import * as errorScreen from "./ns/errorScreen";
import * as privacy from "./ns/privacy";
import * as readAloud from "./ns/readAloud";
import * as reminders from "./ns/reminders";
import * as reports from "./ns/reports";
import * as review from "./ns/review";
import * as shell from "./ns/shell";
import * as speech from "./ns/speech";
import * as validation from "./ns/validation";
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
export const NAMESPACES = { ask, capture, components, customers, demo, errorScreen, privacy, readAloud, reminders, reports, review, shell, speech, validation } as const;

export const messages = {
  en: { ...baseEn, ...ask.en, ...capture.en, ...components.en, ...customers.en, ...demo.en, ...errorScreen.en, ...privacy.en, ...readAloud.en, ...reminders.en, ...reports.en, ...review.en, ...shell.en, ...speech.en, ...validation.en },
  ur: { ...baseUr, ...ask.ur, ...capture.ur, ...components.ur, ...customers.ur, ...demo.ur, ...errorScreen.ur, ...privacy.ur, ...readAloud.ur, ...reminders.ur, ...reports.ur, ...review.ur, ...shell.ur, ...speech.ur, ...validation.ur },
  roman: { ...baseRoman, ...ask.roman, ...capture.roman, ...components.roman, ...customers.roman, ...demo.roman, ...errorScreen.roman, ...privacy.roman, ...readAloud.roman, ...reminders.roman, ...reports.roman, ...review.roman, ...shell.roman, ...speech.roman, ...validation.roman },
} as const satisfies Record<Language, Record<string, string>>;

export const MESSAGE_KEYS = Object.keys(messages.en) as MessageKey[];

/** Renders the text of `key` in `lang` with `{name}` values and optional clauses. */
export function translate(lang: Language, key: MessageKey, params?: TemplateParams): string {
  return renderTemplate(messages[lang][key], params);
}
