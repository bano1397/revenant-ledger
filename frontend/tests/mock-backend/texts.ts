/**
 * TypeScript copies of the Backend wording the Mock_Backend needs at run time:
 * reminder messages (backend/app/reminders/message_builder.py,
 * message_templates.py) and query answers (backend/app/queries/answer_text.py).
 * A test checks that they reproduce the recorded fixtures exactly.
 */

export type ReminderLang = "urdu" | "roman_urdu";
export type AnswerLang = "urdu" | "roman_urdu" | "english";

const FSI = "\u2068";
const PDI = "\u2069";
const RTL_CHAR = /[\u0590-\u08FF\uFB1D-\uFDFF\uFE70-\uFEFF]/u;
const LTR_CHAR = /[A-Za-z\u00C0-\u024F]/u;

export const isolateAlways = (value: string): string => `${FSI}${value}${PDI}`;

export function isolateIfOpposite(value: string, language: ReminderLang): string {
  const opposite = language === "urdu" ? LTR_CHAR : RTL_CHAR;
  return opposite.test(value) ? isolateAlways(value) : value;
}

/** `Rs. 1,250` or `Rs. 1,250.50`, integer operations only. */
export function formatRupees(amountPaisa: number): string {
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

export function displayDate(iso: string, language: ReminderLang): string {
  const [y, m, d] = iso.split("-").map(Number);
  const months = language === "urdu" ? MONTHS_UR : MONTHS_EN;
  return `${d} ${months[m - 1]} ${String(y).padStart(4, "0")}`;
}

const TEMPLATES: Record<ReminderLang, Record<string, string>> = {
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

function fill(template: string, values: Record<string, string>): string {
  return template.replace(/\{(\w+)\}/g, (_, key: string) => values[key] ?? `{${key}}`);
}

export function buildReminderMessage(
  language: ReminderLang,
  opts: {
    customerName: string;
    amountPaisa: number;
    oldestUnpaidDate: string;
    shopName: string | null;
    includeProofSentence: boolean;
  },
): string {
  const tpl = TEMPLATES[language];
  const name = isolateIfOpposite(opts.customerName, language);
  let amount = formatRupees(opts.amountPaisa);
  let when = displayDate(opts.oldestUnpaidDate, language);
  if (language === "urdu") {
    amount = isolateAlways(amount);
    when = isolateAlways(when);
  }
  const sentences = [fill(tpl.fact, { amount, display_date: when })];
  if (opts.includeProofSentence) sentences.push(tpl.proof);
  sentences.push(tpl.ask);
  let block3 = tpl.closing;
  if (opts.shopName !== null) {
    block3 += "\n" + fill(tpl.sign_off, { shop_name: isolateIfOpposite(opts.shopName, language) });
  }
  return [fill(tpl.greeting, { customer_name: name }), sentences.join(" "), block3].join("\n\n");
}

/** Python `urllib.parse.quote(text, safe="")`. */
export function quoteAll(text: string): string {
  return encodeURIComponent(text).replace(
    /[!'()*]/g,
    (c) => "%" + c.charCodeAt(0).toString(16).toUpperCase(),
  );
}

export function shareLink(text: string, phone: string | null): string {
  return `https://wa.me/${phone ?? ""}?text=${quoteAll(text)}`;
}

/** `reminder-<slug>-proof.png` (backend/app/reminders/slug.py). */
export function proofFilename(name: string, customerId: string): string {
  const slug = (text: string) =>
    text
      .normalize("NFKD")
      .replace(/[^\x00-\x7F]/g, "")
      .toLowerCase()
      .replace(/[^a-z0-9]+/g, "-")
      .replace(/^-+|-+$/g, "")
      .slice(0, 40)
      .replace(/^-+|-+$/g, "");
  return `reminder-${slug(name) || slug(customerId) || "customer"}-proof.png`;
}

// ------------------------------------------------------------------ query answers

const ANSWERS: Record<string, Record<AnswerLang, string>> = {
  owes: {
    urdu: "{name} کے ذمے {amount} باقی ہیں۔ سب سے پرانا حساب {date} کا ہے۔",
    roman_urdu: "{name} ke zimme {amount} baqi hain. Sab se purana hisaab {date} ka hai.",
    english: "{name} owes {amount}. The oldest unpaid date is {date}.",
  },
  nothing_due: {
    urdu: "{name} کا کوئی حساب باقی نہیں ہے۔",
    roman_urdu: "{name} ka koi hisaab baqi nahin hai.",
    english: "{name} has nothing due.",
  },
  advance: {
    urdu: "{name} نے {amount} پیشگی ادا کر رکھے ہیں۔",
    roman_urdu: "{name} ne {amount} peshgi ada kiye hue hain.",
    english: "{name} has paid {amount} in advance.",
  },
  choose_customer: {
    urdu: "ملتے جلتے نام ملے ہیں، براہ کرم صحیح گاہک منتخب کریں۔",
    roman_urdu: "Milte julte naam mile hain, meherbani karke sahi customer chunein.",
    english: "Several similar names were found. Please choose the right customer.",
  },
  no_customer: {
    urdu: "اس نام کا کوئی گاہک نہیں ملا۔",
    roman_urdu: "Is naam ka koi customer nahin mila.",
    english: "No customer with that name was found.",
  },
  total: {
    urdu: "کل {amount} باقی ہیں، {count} گاہکوں کے ذمے۔",
    roman_urdu: "Kul {amount} baqi hain, {count} customers ke zimme.",
    english: "A total of {amount} is owed by {count} customers.",
  },
  oldest_header: {
    urdu: "سب سے پرانے ادھار:",
    roman_urdu: "Sab se purane udhaar:",
    english: "Oldest debts:",
  },
  oldest_line: {
    urdu: "{name}: {amount}، {days} دن",
    roman_urdu: "{name}: {amount}, {days} din",
    english: "{name}: {amount}, {days} days",
  },
  nothing_overdue: {
    urdu: "کسی کا ادھار باقی نہیں ہے۔",
    roman_urdu: "Kisi ka udhaar baqi nahin hai.",
    english: "Nothing is overdue.",
  },
  not_understood: {
    urdu:
      "سوال سمجھ نہیں آیا۔ مثال کے طور پر پوچھیں: «احمد کا کتنا ادھار ہے؟»، «کل کتنا ادھار ہے؟»، «سب سے پرانا ادھار»۔",
    roman_urdu:
      'Sawal samajh nahin aaya. Misal ke taur par poochein: "Ahmed ka kitna udhaar hai?", "Kul kitna udhaar hai?", "Sab se purana udhaar".',
    english:
      'I did not understand the question. For example, ask: "How much does Ahmed owe?", "Total outstanding", "Oldest debts".',
  },
};

const reminderLang = (l: AnswerLang): ReminderLang => (l === "urdu" ? "urdu" : "roman_urdu");
const aName = (name: string, l: AnswerLang) => isolateIfOpposite(name, reminderLang(l));
const aAmount = (paisa: number, l: AnswerLang) => {
  const text = formatRupees(Math.abs(paisa));
  return l === "urdu" ? isolateAlways(text) : text;
};
const aDate = (iso: string, l: AnswerLang) => {
  const text = displayDate(iso, reminderLang(l));
  return l === "urdu" ? isolateAlways(text) : text;
};

export type AnswerText = (l: AnswerLang) => string;

export const answerTexts = {
  balance(rec: { customer_name: string; balance_paisa: number; oldest_unpaid_date: string | null }): AnswerText {
    return (l) => {
      if (rec.balance_paisa < 0)
        return fill(ANSWERS.advance[l], { name: aName(rec.customer_name, l), amount: aAmount(rec.balance_paisa, l) });
      if (rec.balance_paisa === 0) return fill(ANSWERS.nothing_due[l], { name: aName(rec.customer_name, l) });
      return fill(ANSWERS.owes[l], {
        name: aName(rec.customer_name, l),
        amount: aAmount(rec.balance_paisa, l),
        date: aDate(rec.oldest_unpaid_date ?? "", l),
      });
    };
  },
  chooseCustomer: ((l) => ANSWERS.choose_customer[l]) as AnswerText,
  noCustomer: ((l) => ANSWERS.no_customer[l]) as AnswerText,
  total(totalPaisa: number, count: number): AnswerText {
    return (l) => fill(ANSWERS.total[l], { amount: aAmount(totalPaisa, l), count: String(count) });
  },
  oldest(items: { customer_name: string; balance_paisa: number; days_overdue: number }[]): AnswerText {
    return (l) => {
      if (items.length === 0) return ANSWERS.nothing_overdue[l];
      const lines = [ANSWERS.oldest_header[l]];
      for (const it of items) {
        lines.push(
          fill(ANSWERS.oldest_line[l], {
            name: aName(it.customer_name, l),
            amount: aAmount(it.balance_paisa, l),
            days: String(it.days_overdue),
          }),
        );
      }
      return lines.join("\n");
    };
  },
  notUnderstood: ((l) => ANSWERS.not_understood[l]) as AnswerText,
};
