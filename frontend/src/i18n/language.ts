/** The three interface Languages (Requirement 4). */
export type Language = "ur" | "roman" | "en";

/** Value of the document `lang` attribute for each Language (Requirement 4.2). */
export type DocLang = "ur" | "ur-Latn" | "en";

export type TextDirection = "rtl" | "ltr";

export const LANGUAGES: readonly Language[] = ["ur", "roman", "en"];

export function isLanguage(value: unknown): value is Language {
  return value === "ur" || value === "roman" || value === "en";
}

export function docLangOf(lang: Language): DocLang {
  if (lang === "ur") return "ur";
  if (lang === "roman") return "ur-Latn";
  return "en";
}

/** Only Urdu script is right-to-left (Requirements 4.3, 4.4). */
export function dirOf(lang: Language): TextDirection {
  return lang === "ur" ? "rtl" : "ltr";
}
