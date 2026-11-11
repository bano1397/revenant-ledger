import type { ReactNode } from "react";
import type { QueryAnswer } from "../../api/schemas";
import { BUTTON_BASE, FOCUS_RING } from "../../components/Button";
import { Icon } from "../../components/Icon";
import { IsolatedText } from "../../components/IsolatedText";
import { ReadAloudButton } from "../../components/ReadAloudButton";
import { RupeeText } from "../../components/RupeeText";
import type { DocLang } from "../../i18n";
import { fmtNullable } from "../../lib/fmtNullable";
import { answerSpeech } from "../../lib/speechText";
import { useLanguage } from "../../state/LanguageProvider";
import type { SpeechOutput } from "../../state/useSpeechOutput";

export const ANSWER_SPEECH_ID = "answer";

const ANSWER_DOC_LANG: Record<QueryAnswer["answer_language"], DocLang> = {
  urdu: "ur",
  roman_urdu: "ur-Latn",
  english: "en",
};

/** Which body the card shows, from `intent.kind` and `match_status` (Requirements 14.12 to 14.17). */
export type AnswerView = "balance" | "candidates" | "none" | "total" | "topOverdue" | "unknown";

export function answerView(a: QueryAnswer): AnswerView {
  switch (a.intent.kind) {
    case "customer_balance":
      if (a.match_status === "exact") return "balance";
      if (a.match_status === "probable" || a.match_status === "ambiguous") return "candidates";
      return "none";
    case "total_outstanding":
      return "total";
    case "top_overdue":
      return "topOverdue";
    case "unknown":
      return "unknown";
  }
}

/** `message_ur` under the answer only in Urdu when the answer is in another language (Requirement 14.18). */
export function showsMessageUr(a: QueryAnswer, lang: string): boolean {
  return lang === "ur" && a.answer_language !== "urdu" && typeof a.message_ur === "string" && a.message_ur !== "";
}

export interface AnswerCardProps {
  answer: QueryAnswer;
  /** Sends the second `POST /queries` with the chosen candidate (Requirement 14.13). */
  onChoose: (customerId: string) => void;
  /** Disables the candidate buttons while a request runs. */
  busy: boolean;
  speech: SpeechOutput;
}

function Fact({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="flex flex-wrap items-baseline gap-x-2">
      <dt className="text-paper-200">{label}</dt>
      <dd className="font-semibold text-paper-50">{children}</dd>
    </div>
  );
}

/**
 * One question answer. Every figure comes from the answer fields and
 * `answer_text` is shown exactly as returned in its `direction` (Requirement 14.19).
 */
export function AnswerCard({ answer, onChoose, busy, speech }: AnswerCardProps) {
  const { lang, t, formatDate, formatNumber } = useLanguage();
  const view = answerView(answer);
  const na = t("common.notAvailable");
  const date = (iso: string | null | undefined) => fmtNullable(iso, formatDate, na);
  const days = (n: number | null | undefined) => fmtNullable(n, formatNumber, na);

  return (
    <section
      aria-labelledby="ask-answer-heading"
      data-view={view}
      className="flex flex-col gap-4 rounded-2xl border-2 border-night-600 bg-night-800 p-4 text-paper-50"
    >
      <h2 id="ask-answer-heading" className="flex items-center gap-2 text-xl font-bold">
        <Icon name="ask" />
        <span>{t("ask.answerHeading")}</span>
      </h2>

      <p
        data-testid="answer-text"
        dir={answer.direction}
        lang={ANSWER_DOC_LANG[answer.answer_language]}
        className="whitespace-pre-wrap break-words text-lg"
      >
        {answer.answer_text}
      </p>
      {showsMessageUr(answer, lang) && (
        <p data-testid="answer-message-ur" lang="ur" dir="rtl" className="whitespace-pre-wrap break-words text-base text-paper-200">
          {answer.message_ur}
        </p>
      )}

      {view === "balance" && (
        <dl className="flex flex-col gap-2" data-advance={answer.is_advance === true}>
          <Fact label={t("readAloud.customer")}>
            <IsolatedText text={answer.customer_name ?? answer.intent.customer_name ?? na} />
          </Fact>
          <Fact label={t("ask.balance")}>
            {answer.balance_paisa === null || answer.balance_paisa === undefined ? (
              na
            ) : (
              <RupeeText paisa={answer.balance_paisa} balance />
            )}
          </Fact>
          <Fact label={t("ask.daysOverdue")}>{days(answer.days_overdue)}</Fact>
          <Fact label={t("ask.oldestUnpaid")}>{date(answer.oldest_unpaid_date)}</Fact>
        </dl>
      )}

      {view === "candidates" && answer.candidates.length > 0 && (
        <div role="group" aria-labelledby="ask-candidates-label" className="flex flex-col gap-2">
          <p id="ask-candidates-label" className="font-semibold">
            {t("ask.chooseCustomer")}
          </p>
          <div className="flex flex-wrap gap-3">
            {answer.candidates.map((c) => (
              <button
                key={c.customer_id}
                type="button"
                disabled={busy}
                data-customer-id={c.customer_id}
                onClick={() => onChoose(c.customer_id)}
                className={`${BUTTON_BASE} ${FOCUS_RING} border-2 border-night-600 bg-night-900 text-paper-50 hover:bg-night-700`}
              >
                <Icon name="customers" />
                <IsolatedText text={c.customer_name} />
              </button>
            ))}
          </div>
        </div>
      )}

      {view === "total" && (
        <dl className="flex flex-col gap-2">
          <Fact label={t("ask.totalOutstanding")}>
            {answer.total_outstanding_paisa === null || answer.total_outstanding_paisa === undefined ? (
              na
            ) : (
              <RupeeText paisa={answer.total_outstanding_paisa} />
            )}
          </Fact>
          <Fact label={t("ask.customerCount")}>{days(answer.customer_count)}</Fact>
        </dl>
      )}

      {view === "topOverdue" && answer.items.length > 0 && (
        <div className="flex flex-col gap-2">
          <h3 className="font-semibold">{t("ask.topOverdue")}</h3>
          <ol className="flex flex-col gap-2">
            {answer.items.map((item) => (
              <li
                key={item.customer_id}
                data-customer-id={item.customer_id}
                className="flex flex-col gap-1 rounded-xl bg-night-900 p-3"
              >
                <IsolatedText text={item.customer_name} className="font-semibold" />
                <dl className="flex flex-col gap-1">
                  <Fact label={t("ask.balance")}>
                    <RupeeText paisa={item.balance_paisa} balance />
                  </Fact>
                  <Fact label={t("ask.daysOverdue")}>{formatNumber(item.days_overdue)}</Fact>
                  <Fact label={t("ask.oldestUnpaid")}>{formatDate(item.oldest_unpaid_date)}</Fact>
                </dl>
              </li>
            ))}
          </ol>
        </div>
      )}

      <ReadAloudButton id={ANSWER_SPEECH_ID} item={answerSpeech(answer)} speech={speech} />

      <details className="text-sm text-paper-200">
        <summary className={`flex min-h-12 cursor-pointer items-center gap-2 rounded-lg ${FOCUS_RING}`}>
          <Icon name="info" size={20} />
          <span>{t("ask.details")}</span>
        </summary>
        <p className="pt-2" data-parser={answer.parser_used}>
          {t("ask.parserUsed", { parser: t(`ask.parser.${answer.parser_used}`) })}
        </p>
      </details>
    </section>
  );
}
