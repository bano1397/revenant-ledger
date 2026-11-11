/**
 * Reminder wording for Demo Mode, ported from the Backend so a demo draft
 * reads exactly like a real one:
 * `backend/app/reminders/message_templates.py`, `message_builder.py`,
 * `rupee_text.py`, `display_date.py`, `bidi.py`, `share.py` and `slug.py`.
 *
 * Known difference: Python decides "opposite direction" from the Unicode bidi
 * class (R/AL vs L). JavaScript regexes have no bidi-class property, so a
 * letter of an RTL script (Arabic, Hebrew, Syriac, Thaana, N'Ko) counts as
 * RTL and any other letter as LTR.
 */
import type { Share } from "../api/schemas";

export type ReminderLanguage = "urdu" | "roman_urdu";

const FSI = "\u2068";
const PDI = "\u2069";
const RTL_LETTER = /(?=[\p{Script=Arabic}\p{Script=Hebrew}\p{Script=Syriac}\p{Script=Thaana}\p{Script=Nko}])\p{L}/u;
const LTR_LETTER = /(?![\p{Script=Arabic}\p{Script=Hebrew}\p{Script=Syriac}\p{Script=Thaana}\p{Script=Nko}])\p{L}/u;

export const isolateAlways = (value: string): string => `${FSI}${value}${PDI}`;

export function isolateIfOpposite(value: string, language: ReminderLanguage): string {
  const opposite = language === "urdu" ? LTR_LETTER : RTL_LETTER;
  return opposite.test(value) ? isolateAlways(value) : value;
}

/** `Rs. 1,250` or `Rs. 1,250.50`, integer operations only. */
export function formatRupees(amountPaisa: number): string {
  if (!Number.isSafeInteger(amountPaisa) || amountPaisa < 0) {
    throw new RangeError("amount_paisa must be a non-negative safe integer");
  }
  const paisa = amountPaisa % 100;
  const rupees = (amountPaisa - paisa) / 100;
  const grouped = String(rupees).replace(/\B(?=(\d{3})+(?!\d))/g, ",");
  return paisa === 0 ? `Rs. ${grouped}` : `Rs. ${grouped}.${String(paisa).padStart(2, "0")}`;
}

const MONTHS_EN = [
  "January", "February", "March", "April", "May", "June", "July",
  "August", "September", "October", "November", "December",
];
const MONTHS_UR = [
  "جنوری", "فروری", "مارچ", "اپریل", "مئی", "جون",
  "جولائی", "اگست", "ستمبر", "اکتوبر", "نومبر", "دسمبر",
];

/** `3 October 2026` or `3 اکتوبر 2026` (ASCII digits). */
export function displayDate(iso: string, language: ReminderLanguage): string {
  const [y, m, d] = iso.split("-").map(Number);
  const months = language === "urdu" ? MONTHS_UR : MONTHS_EN;
  return `${d} ${months[m - 1]} ${String(y).padStart(4, "0")}`;
}

interface Template {
  greeting: string;
  fact: string;
  proof: string;
  ask: string;
  closing: string;
  sign_off: string;
}

const TEMPLATES: Record<ReminderLanguage, Template> = {
  urdu: {
    greeting: "السلام علیکم {customer_name}،",
    fact: "ہمارے کھاتے کے مطابق آپ کے ذمے {amount} باقی ہیں، جن میں سب سے پرانا حساب {display_date} کا ہے۔",
    proof: "حوالے کے لیے ہمارے کھاتے کے صفحے کی تصویر ساتھ شامل ہے۔",
    ask: "جب آپ کو سہولت ہو، براہِ مہربانی یہ رقم ادا کر دیجیے۔",
    closing: "آپ کے تعاون کا شکریہ۔",
    sign_off: "{shop_name}",
  },
  roman_urdu: {
    greeting: "Assalam o Alaikum {customer_name},",
    fact: "Hamare khate ke mutabiq aap ke zimme {amount} baqi hain, jin mein sab se purana hisaab {display_date} ka hai.",
    proof: "Hawale ke liye hamare khate ke safhe ki tasveer saath shamil hai.",
    ask: "Jab aapko suhulat ho, meherbani karke yeh raqam ada kar dijiye.",
    closing: "Aap ke taawun ka shukriya.",
    sign_off: "{shop_name}",
  },
};

const fill = (template: string, values: Record<string, string>): string =>
  template.replace(/\{(\w+)\}/g, (whole, key: string) => values[key] ?? whole);

export interface MessageParts {
  customerName: string;
  amountPaisa: number;
  oldestUnpaidDate: string;
  shopName: string | null;
  includeProofSentence: boolean;
}

/** `build_message`: greeting, fact (+ proof) + ask, closing (+ shop line). */
export function buildReminderMessage(language: ReminderLanguage, parts: MessageParts): string {
  const tpl = TEMPLATES[language];
  const name = isolateIfOpposite(parts.customerName, language);
  let amount = formatRupees(parts.amountPaisa);
  let when = displayDate(parts.oldestUnpaidDate, language);
  if (language === "urdu") {
    amount = isolateAlways(amount);
    when = isolateAlways(when);
  }
  const sentences = [fill(tpl.fact, { amount, display_date: when })];
  if (parts.includeProofSentence) sentences.push(tpl.proof);
  sentences.push(tpl.ask);
  let block3 = tpl.closing;
  if (parts.shopName !== null) {
    block3 += "\n" + fill(tpl.sign_off, { shop_name: isolateIfOpposite(parts.shopName, language) });
  }
  return [fill(tpl.greeting, { customer_name: name }), sentences.join(" "), block3].join("\n\n");
}

/** Python `urllib.parse.quote(text, safe="")`. */
export function quoteAll(text: string): string {
  return encodeURIComponent(text).replace(/[!'()*]/g, (c) => "%" + c.charCodeAt(0).toString(16).toUpperCase());
}

/** WhatsApp share prefix; the only external URL literal in `src/` (Requirement 16.2). */
export const WA_ME_PREFIX = "https://wa.me/";
/** `build_share_link`: WA_ME_PREFIX + `<phone>?text=<encoded>`; no phone gives `wa.me/?text=`. */
export const buildShareLink = (text: string, phone: string | null): string =>
  `${WA_ME_PREFIX}${phone ?? ""}?text=${quoteAll(text)}`;

export const proofUrlFor = (reminderId: string): string => `/reminders/${reminderId}/proof`;

/** `build_share_object`: link and text only for an approved reminder. */
export function buildShareObject(r: {
  reminder_id: string;
  status: string;
  message_text: string;
  share_link: string | null;
  proof_filename: string | null;
}): Share {
  const approved = r.status === "approved";
  const hasProof = r.proof_filename !== null;
  return {
    share_link: approved ? r.share_link : null,
    share_text: approved ? r.message_text : null,
    proof_url: hasProof ? proofUrlFor(r.reminder_id) : null,
    proof_filename: hasProof ? r.proof_filename : null,
    proof_content_type: hasProof ? "image/png" : null,
  };
}

function slug(text: string): string {
  const ascii = text
    .normalize("NFKD")
    .replace(/[^\x00-\x7F]/g, "")
    .toLowerCase();
  return ascii
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-+|-+$/g, "")
    .slice(0, 40)
    .replace(/^-+|-+$/g, "");
}

/** `reminder-<customer slug>-proof.png`. */
export const proofFilename = (name: string, customerId: string): string =>
  `reminder-${slug(name) || slug(customerId) || "customer"}-proof.png`;
