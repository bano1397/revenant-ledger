import {
  createContext,
  useCallback,
  useContext,
  useLayoutEffect,
  useMemo,
  useState,
  type ReactNode,
} from "react";
import {
  dirOf,
  docLangOf,
  isLanguage,
  translate,
  type DocLang,
  type Language,
  type MessageKey,
  type TemplateParams,
  type TextDirection,
} from "../i18n";
import { formatDate as formatIsoDate } from "../lib/dates";
import { localiseDigits } from "../lib/digits";
import { rupeeText } from "../lib/money";
import * as storage from "./storage";

/**
 * Stored value if valid; else Urdu when the browser language starts with "ur";
 * else English. Never throws (Requirements 4.6, 4.7).
 */
export function resolveInitialLanguage(
  stored: string | null | undefined,
  browserLang: string | undefined,
): Language {
  if (isLanguage(stored)) return stored;
  if (typeof browserLang === "string" && browserLang.toLowerCase().startsWith("ur")) return "ur";
  return "en";
}

export interface LanguageContextValue {
  lang: Language;
  dir: TextDirection;
  docLang: DocLang;
  setLanguage: (lang: Language) => void;
  urduDigits: boolean;
  setUrduDigits: (on: boolean) => void;
  t: (key: MessageKey, params?: TemplateParams) => string;
  formatDate: (iso: string) => string;
  formatNumber: (n: number) => string;
  formatRupees: (paisa: number) => string;
}

const LanguageContext = createContext<LanguageContextValue | null>(null);

function browserLanguage(): string | undefined {
  try {
    return typeof navigator === "undefined" ? undefined : navigator.language;
  } catch {
    return undefined;
  }
}

export function LanguageProvider({ children }: { children: ReactNode }) {
  const [lang, setLang] = useState<Language>(() =>
    resolveInitialLanguage(storage.getLanguage(), browserLanguage()),
  );
  const [urduDigits, setDigits] = useState<boolean>(() => storage.getUrduDigits());

  const dir = dirOf(lang);
  const docLang = docLangOf(lang);

  // Layout effect: attributes change before paint, in the same commit as the text.
  useLayoutEffect(() => {
    document.documentElement.lang = docLang;
    document.documentElement.dir = dir;
  }, [docLang, dir]);

  const setLanguage = useCallback((next: Language) => {
    setLang(next);
    storage.setLanguage(next);
  }, []);

  const setUrduDigits = useCallback((on: boolean) => {
    setDigits(on);
    storage.setUrduDigits(on);
  }, []);

  const value = useMemo<LanguageContextValue>(() => {
    const digitOpts = { urduDigits };
    return {
      lang,
      dir,
      docLang,
      setLanguage,
      urduDigits,
      setUrduDigits,
      t: (key, params) => translate(lang, key, params),
      formatDate: (iso) => formatIsoDate(iso, lang, digitOpts),
      formatNumber: (n) => localiseDigits(String(n), lang, digitOpts),
      formatRupees: (paisa) => rupeeText(paisa, lang, digitOpts),
    };
  }, [lang, dir, docLang, setLanguage, urduDigits, setUrduDigits]);

  return <LanguageContext.Provider value={value}>{children}</LanguageContext.Provider>;
}

export function useLanguage(): LanguageContextValue {
  const ctx = useContext(LanguageContext);
  if (ctx === null) {
    throw new Error("useLanguage must be used inside <LanguageProvider>");
  }
  return ctx;
}
