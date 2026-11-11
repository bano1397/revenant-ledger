import { useRef, useState, type FormEvent } from "react";
import { queries } from "../../api/endpoints";
import type { QueryBody } from "../../api/endpoints/queries";
import { isApiError, networkError, type ApiError } from "../../api/errors";
import type { QueryAnswer } from "../../api/schemas";
import { Button, FOCUS_RING } from "../../components/Button";
import { ErrorScreen } from "../../components/ErrorScreen";
import { Field, INPUT_CLASS } from "../../components/Field";
import { Skeleton } from "../../components/Skeleton";
import type { MessageKey } from "../../i18n";
import type { ErrorAction } from "../../i18n/errorActions";
import { renderErrorText } from "../../i18n/errorCatalog";
import { buildQueryRequest } from "../../lib/requestBuilders";
import { useLanguage } from "../../state/LanguageProvider";
import { useRequest } from "../../state/useRequest";
import { useSpeechOutput } from "../../state/useSpeechOutput";
import { AnswerCard } from "./AnswerCard";
import { useVoiceInput } from "./useVoiceInput";
import { DemoSampleNote } from "../../components/DemoBadge";

/** A question gets no answer after this long: `NETWORK_ERROR` (Requirement 14.21). */
export const QUERY_TIMEOUT_MS = 15_000;

export const EXAMPLE_KEYS = ["ask.example1", "ask.example2", "ask.example3"] as const satisfies readonly MessageKey[];

interface Asked {
  body: QueryBody;
  answer: QueryAnswer;
}

function asApiError(err: unknown): ApiError {
  return isApiError(err) ? err : networkError(err);
}

/**
 * Question Box (Requirement 14). The question text and the answer live only
 * in this component's state (Requirement 14.23). A voice transcript only
 * fills the text field; it is sent like typed text when "ask" is pressed.
 */
export function AskPage() {
  const { lang, urduDigits, t } = useLanguage();
  const speech = useSpeechOutput();
  const [text, setText] = useState("");
  const [invalid, setInvalid] = useState(false);
  const [dismissed, setDismissed] = useState<unknown>(undefined);
  const bodyRef = useRef<QueryBody | null>(null);
  const voice = useVoiceInput({
    onTranscript: (transcript) => {
      setText(transcript);
      setInvalid(false);
    },
  });

  const request = useRequest<Asked>(
    async (signal) => {
      const body = bodyRef.current as QueryBody;
      const answer = await queries.askQuestion(body, { signal, timeoutMs: QUERY_TIMEOUT_MS });
      return { body, answer };
    },
    [],
    { immediate: false },
  );
  const loading = request.status === "loading";

  const send = (body: QueryBody) => {
    bodyRef.current = body;
    setDismissed(undefined);
    request.run();
  };

  const ask = (e: FormEvent) => {
    e.preventDefault();
    if (loading) return;
    const body = buildQueryRequest(text, lang);
    if ("error" in body) {
      setInvalid(true);
      return;
    }
    setInvalid(false);
    send(body);
  };

  const choose = (customerId: string) => {
    const asked = request.data;
    if (asked === undefined || loading) return;
    // Same text as the question that produced the candidates (Requirement 14.13).
    send({ ...asked.body, customer_id: customerId });
  };

  const onErrorAction = (action: ErrorAction) => {
    if (action.kind === "retry") {
      setDismissed(undefined);
      request.retry();
      return;
    }
    // Any other action closes the error; the typed text stays in the field.
    setDismissed(request.error);
  };

  const showError = request.status === "error" && request.error !== dismissed;

  return (
    <div className="flex flex-col gap-6">
      <h1 className="text-2xl font-bold">{t("shell.title.ask")}</h1>
      <DemoSampleNote />

      <form noValidate onSubmit={ask} className="flex flex-col gap-4">
        <div className="flex items-end gap-2">
          <div className="min-w-0 flex-1">
            <Field
              label={t("ask.fieldLabel")}
              hint={t("ask.fieldHint")}
              error={invalid ? renderErrorText("QUERY_TEXT_INVALID", lang, {}, { urduDigits }) : undefined}
              errorLabel={t("components.errorLabel")}
            >
              {(control) => (
                <input
                  {...control}
                  type="text"
                  name="question"
                  autoComplete="off"
                  value={text}
                  onChange={(e) => {
                    setText(e.target.value);
                    setInvalid(false);
                  }}
                  className={INPUT_CLASS}
                />
              )}
            </Field>
          </div>
          {voice.button}
        </div>
        {voice.status}

        <div role="group" aria-labelledby="ask-examples-label" className="flex flex-col gap-2">
          <p id="ask-examples-label" className="text-base font-semibold text-paper-50">
            {t("ask.examplesLabel")}
          </p>
          <div className="flex flex-wrap gap-2">
            {EXAMPLE_KEYS.map((key) => (
              <button
                key={key}
                type="button"
                data-example={key}
                onClick={() => {
                  setText(t(key));
                  setInvalid(false);
                }}
                className={`inline-flex min-h-12 min-w-12 items-center rounded-full border-2 border-night-600 bg-night-900 px-4 text-start text-base text-paper-50 hover:bg-night-700 ${FOCUS_RING}`}
              >
                {t(key)}
              </button>
            ))}
          </div>
        </div>

        <Button
          type="submit"
          icon="ask"
          label={t("ask.submit")}
          variant="primary"
          disabled={loading}
          aria-busy={loading}
        />
      </form>

      {loading && request.showLoading && <Skeleton label={t("ask.loading")} lines={3} />}

      {showError && (
        <ErrorScreen error={asApiError(request.error)} screen="ask" onAction={onErrorAction} disabled={loading} />
      )}

      {request.status === "success" && request.data !== undefined && (
        <AnswerCard answer={request.data.answer} onChoose={choose} busy={loading} speech={speech} />
      )}
    </div>
  );
}
