/**
 * Base English strings. This object defines the base key set; `ur.ts` and
 * `roman.ts` must provide every key (compile-time check through their type).
 * Feature strings live in `ns/<feature>.ts` and are merged in `index.ts`.
 */
export const en = {
  "app.name": "Revenant Ledger",
  "app.logoAlt": "Revenant Ledger logo",

  "nav.scan": "Scan",
  "nav.customers": "Customers",
  "nav.reminders": "Reminders",
  "nav.ask": "Ask",
  "nav.reports": "Reports",

  "lang.switch": "Language",
  "lang.ur": "اردو",
  "lang.roman": "Roman Urdu",
  "lang.en": "English",

  "entryType.udhaar": "Credit given (udhaar)",
  "entryType.jama": "Payment received (jama)",

  "action.confirm": "Confirm",
  "action.reject": "Reject",
  "action.edit": "Edit",
  "action.save": "Save",
  "action.cancel": "Cancel",
  "action.retry": "Try again",
  "action.back": "Back",
  "action.close": "Close",
  "action.next": "Next",
  "action.readAloud": "Read aloud",
  "action.stop": "Stop",
  "action.showMore": "Show more",

  "field.unclear": "unclear",
  "field.checkThis": "check this",
  "field.pleaseCheck": "please check",
  "common.notAvailable": "not available",
} as const;

export type BaseKey = keyof typeof en;
