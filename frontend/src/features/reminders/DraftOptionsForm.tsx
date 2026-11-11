import { useId, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { reminders } from "../../api/endpoints";
import type { ApiError } from "../../api/errors";
import { Button, FOCUS_RING } from "../../components/Button";
import { ErrorScreen } from "../../components/ErrorScreen";
import { Field, INPUT_CLASS } from "../../components/Field";
import { Icon } from "../../components/Icon";
import type { ErrorAction } from "../../i18n/errorActions";
import { buildDraftBody, countChars, reminderLanguageFor, type ReminderLanguage } from "../../lib/requestBuilders";
import { MAX_SHOP_NAME_CHARS } from "../../lib/validators";
import { useLanguage } from "../../state/LanguageProvider";
import { useOnline } from "../../state/OnlineProvider";
import { asApiError } from "./asApiError";

export interface DraftOptionsFormProps {
  customerId: string;
  /** Closes the form without sending anything. */
  onClose: () => void;
  headingLevel?: 3 | 4;
}

/** Path of the draft screen for one reminder (built in task 10.2). */
export function reminderScreenPath(reminderId: string): string {
  return `/reminders/${encodeURIComponent(reminderId)}`;
}

const LANGUAGE_CHOICES: readonly { value: ReminderLanguage; key: "reminders.form.langUrdu" | "reminders.form.langRoman" }[] = [
  { value: "urdu", key: "reminders.form.langUrdu" },
  { value: "roman_urdu", key: "reminders.form.langRoman" },
];

/**
 * Options for a new draft (Requirements 13.5, 13.27, 4.19): message language
 * (preselected only from Urdu or Roman Urdu), optional shop name of at most
 * 100 characters with a counter, and "mention the proof" (checked). The
 * request is sent only when "write draft" is pressed; nothing is sent to the
 * customer.
 */
export function DraftOptionsForm({ customerId, onClose, headingLevel = 4 }: DraftOptionsFormProps) {
  const { t, lang, formatNumber } = useLanguage();
  const { canMutate } = useOnline();
  const navigate = useNavigate();
  const headingId = useId();
  const counterId = useId();
  const H = `h${headingLevel}` as const;
  const [language, setLanguage] = useState<ReminderLanguage | undefined>(() => reminderLanguageFor(lang));
  const [shopName, setShopName] = useState("");
  const [tooLong, setTooLong] = useState(false);
  const [includeProof, setIncludeProof] = useState(true);
  const [pending, setPending] = useState(false);
  const pendingRef = useRef(false);
  const [error, setError] = useState<ApiError | undefined>(undefined);

  function changeShopName(text: string) {
    if (countChars(text) > MAX_SHOP_NAME_CHARS) {
      setTooLong(true);
      return;
    }
    setTooLong(false);
    setShopName(text);
  }

  async function write() {
    if (pendingRef.current || language === undefined) return;
    pendingRef.current = true;
    setPending(true);
    setError(undefined);
    try {
      const draft = await reminders.createDraft(
        buildDraftBody({ customerId, language, shopName, includeProofNote: includeProof }),
      );
      navigate(reminderScreenPath(draft.reminder_id));
    } catch (err) {
      setError(asApiError(err));
    } finally {
      pendingRef.current = false;
      setPending(false);
    }
  }

  function onErrorAction(action: ErrorAction) {
    if (action.kind === "open_draft") navigate(reminderScreenPath(action.reminderId));
    else if (action.kind === "retry") void write();
    else onClose();
  }

  return (
    <section aria-labelledby={headingId} className="flex flex-col gap-4 rounded-xl border-2 border-lantern-400/40 p-3" data-draft-form={customerId}>
      <H id={headingId} className="flex items-center gap-2 text-lg font-semibold">
        <Icon name="remind" size={20} />
        <span>{t("reminders.form.heading")}</span>
      </H>
      <fieldset className="flex flex-col gap-2">
        <legend className="text-base font-semibold">{t("reminders.form.language")}</legend>
        {LANGUAGE_CHOICES.map((choice) => (
          <label key={choice.value} className="flex min-h-12 cursor-pointer items-center gap-3 text-base">
            <input
              type="radio"
              name={`${headingId}-language`}
              value={choice.value}
              className={`h-6 w-6 shrink-0 accent-lantern-400 ${FOCUS_RING}`}
              checked={language === choice.value}
              onChange={() => setLanguage(choice.value)}
            />
            <span>{t(choice.key)}</span>
          </label>
        ))}
      </fieldset>
      <Field
        label={t("reminders.form.shopName")}
        error={tooLong ? t("validation.shopNameTooLong", { max: formatNumber(MAX_SHOP_NAME_CHARS) }) : undefined}
      >
        {(control) => (
          <input
            {...control}
            aria-describedby={[control["aria-describedby"], counterId].filter(Boolean).join(" ")}
            type="text"
            autoComplete="off"
            className={INPUT_CLASS}
            value={shopName}
            onChange={(e) => changeShopName(e.target.value)}
          />
        )}
      </Field>
      <p id={counterId} className="-mt-3 text-sm text-paper-200 tabular-nums" data-counter>
        <span className="sr-only">{t("reminders.form.counterLabel")} </span>
        {t("reminders.form.counter", {
          used: formatNumber(countChars(shopName)),
          max: formatNumber(MAX_SHOP_NAME_CHARS),
        })}
      </p>
      <label className="flex min-h-12 cursor-pointer items-center gap-3 text-base">
        <input
          type="checkbox"
          className={`h-6 w-6 shrink-0 accent-lantern-400 ${FOCUS_RING}`}
          checked={includeProof}
          onChange={(e) => setIncludeProof(e.target.checked)}
        />
        <span>{t("reminders.form.proof")}</span>
      </label>
      {language === undefined && (
        <p className="flex items-center gap-2 text-base text-paper-100">
          <Icon name="info" size={20} />
          <span>{t("reminders.form.chooseLanguage")}</span>
        </p>
      )}
      <p className="text-sm text-paper-200">{t("reminders.form.noSend")}</p>
      {error !== undefined && (
        <ErrorScreen error={error} screen="reminders" onAction={onErrorAction} disabled={pending} />
      )}
      <div className="flex flex-wrap gap-3">
        <Button
          variant="primary"
          icon={pending ? "loading" : "edit"}
          label={pending ? t("reminders.form.writing") : t("reminders.form.write")}
          aria-busy={pending}
          disabled={language === undefined || pending || !canMutate}
          onClick={() => void write()}
        />
        <Button icon="reject" label={t("reminders.form.cancel")} disabled={pending} onClick={onClose} />
      </div>
    </section>
  );
}
