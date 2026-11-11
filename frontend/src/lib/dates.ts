import type { Language } from "../i18n/language";
import { localiseDigits, type DigitOptions } from "./digits";

const MONTHS: Record<Language, readonly string[]> = {
  ur: ["جنوری", "فروری", "مارچ", "اپریل", "مئی", "جون", "جولائی", "اگست", "ستمبر", "اکتوبر", "نومبر", "دسمبر"],
  roman: ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"],
  en: [
    "January",
    "February",
    "March",
    "April",
    "May",
    "June",
    "July",
    "August",
    "September",
    "October",
    "November",
    "December",
  ],
};

const ISO_DATE = /^(\d{4})-(\d{2})-(\d{2})$/;

function isLeapYear(year: number): boolean {
  return (year % 4 === 0 && year % 100 !== 0) || year % 400 === 0;
}

function daysInMonth(year: number, month: number): number {
  if (month === 2) return isLeapYear(year) ? 29 : 28;
  return [4, 6, 9, 11].includes(month) ? 30 : 31;
}

/**
 * Turns an ISO `YYYY-MM-DD` string into display text by string position, with
 * no `Date` object (no timezone shift). Input that is not a valid ISO date is
 * returned unchanged so Backend text is never hidden.
 * "2024-11-05" -> "5 نومبر 2024" (ur), "5 Nov 2024" (roman), "5 November 2024" (en).
 */
export function formatDate(iso: string, lang: Language, opts: DigitOptions = {}): string {
  const m = ISO_DATE.exec(iso);
  if (m === null) return iso;
  const yearText = m[1] ?? "";
  const month = Number(m[2]);
  const day = Number(m[3]);
  const year = Number(yearText);
  if (month < 1 || month > 12 || day < 1 || day > daysInMonth(year, month)) return iso;
  const text = `${day} ${MONTHS[lang][month - 1] ?? ""} ${yearText}`;
  return localiseDigits(text, lang, opts);
}
