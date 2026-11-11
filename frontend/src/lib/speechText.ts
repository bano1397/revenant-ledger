import type { Balance, PageRow, QueryAnswer, Reminder, RowStatus } from "../api/schemas";
import { translate, type MessageKey } from "../i18n";
import type { Language } from "../i18n/language";
import { ackKey } from "../state/useAckStore";
import { formatDate } from "./dates";
import { fieldDisplay, fieldDisplayText } from "./fieldDisplay";
import { FIELD_KEYS, lanternState, type FieldKey } from "./lantern";
import { describeBalance, splitPaisa } from "./money";

/** Text to pass to Speech_Output together with the Language of its voice (Requirement 6.3). */
export interface SpokenItem {
  text: string;
  lang: Language;
}

const FIELD_LABEL: Record<FieldKey, MessageKey> = {
  date: "readAloud.date",
  customer: "readAloud.customer",
  item: "readAloud.item",
  amount_paisa: "readAloud.amount",
  type: "readAloud.type",
};

const STATUS_LABEL: Record<RowStatus, MessageKey> = {
  proposed: "readAloud.statusProposed",
  confirmed: "readAloud.statusConfirmed",
  rejected: "readAloud.statusRejected",
};

function sentenceSep(lang: Language): string {
  return lang === "ur" ? "۔ " : ". ";
}

function commaSep(lang: Language): string {
  return lang === "ur" ? "، " : ", ";
}

/**
 * An amount as words and numbers from `splitPaisa` (Requirement 6.5): whole
 * rupees, then paisa only when the remainder is not zero. Latin digits and no
 * separators, so the speech engine reads the exact number with no rounding.
 */
export function spokenAmount(p: number, lang: Language): string {
  const { rupees, paisa } = splitPaisa(p);
  const absRupees = rupees < 0 ? -rupees : rupees;
  const absPaisa = paisa < 0 ? -paisa : paisa;
  const text =
    absPaisa === 0
      ? translate(lang, "readAloud.rupees", { rupees: absRupees })
      : translate(lang, "readAloud.rupeesPaisa", { rupees: absRupees, paisa: absPaisa });
  return p < 0 ? translate(lang, "readAloud.minus", { amount: text }) : text;
}

function spokenField(row: PageRow, key: FieldKey, lang: Language, acked: ReadonlySet<string>): string {
  const field = row.fields[key];
  const display = fieldDisplay(field, key, lang);
  // Unclear fields are spoken as the word "unclear" (Requirement 6.4); amounts from splitPaisa.
  const value =
    display.kind === "value" && key === "amount_paisa" && typeof field.current === "number"
      ? spokenAmount(field.current, lang)
      : fieldDisplayText(display, lang);
  const lantern = lanternState(field, acked.has(ackKey(row.row_id, key)));
  const marker =
    lantern.reason === "low"
      ? translate(lang, "field.checkThis")
      : lantern.reason === "medium"
        ? translate(lang, "field.pleaseCheck")
        : null;
  const spoken = `${translate(lang, FIELD_LABEL[key])}: ${value}`;
  return marker === null ? spoken : `${spoken}${commaSep(lang)}${marker}`;
}

/**
 * The spoken sentences of a Page_Card, one per part: line, the five fields in
 * card order, then the status. `acked` holds `${rowId}:${field}` keys.
 */
export function cardSpeechParts(row: PageRow, lang: Language, acked: ReadonlySet<string> = new Set()): string[] {
  return [
    translate(lang, "readAloud.line", { n: row.line_number }),
    ...FIELD_KEYS.map((key) => spokenField(row, key, lang, acked)),
    `${translate(lang, "readAloud.status")}: ${translate(lang, STATUS_LABEL[row.status])}`,
  ];
}

export function cardSpeech(row: PageRow, lang: Language, acked: ReadonlySet<string> = new Set()): SpokenItem {
  return { text: cardSpeechParts(row, lang, acked).join(sentenceSep(lang)), lang };
}

/** A balance card: due, advance or nothing due, then the oldest unpaid date when present. */
export function balanceSpeech(b: Balance, lang: Language): SpokenItem {
  const { kind, absPaisa } = describeBalance(b.balance_paisa);
  const amount = spokenAmount(absPaisa, lang);
  const parts = [
    kind === "due"
      ? translate(lang, "readAloud.balanceDue", { name: b.customer_name, amount })
      : kind === "advance"
        ? translate(lang, "readAloud.balanceAdvance", { name: b.customer_name, amount })
        : translate(lang, "readAloud.balanceClear", { name: b.customer_name }),
  ];
  if (b.oldest_unpaid_date !== null) {
    parts.push(
      translate(lang, "readAloud.oldestUnpaid", {
        date: formatDate(b.oldest_unpaid_date, lang),
        days: b.days_overdue,
      }),
    );
  }
  return { text: parts.join(sentenceSep(lang)), lang };
}

/** A reminder draft is spoken as its message text, in the message's own Language. */
export function draftSpeech(r: Reminder): SpokenItem {
  return { text: r.message_text, lang: r.language === "urdu" ? "ur" : "roman" };
}

/** A question answer is spoken as `answer_text`, in the answer's Language. */
export function answerSpeech(a: QueryAnswer): SpokenItem {
  const lang: Language = a.answer_language === "urdu" ? "ur" : a.answer_language === "roman_urdu" ? "roman" : "en";
  return { text: a.answer_text, lang };
}
