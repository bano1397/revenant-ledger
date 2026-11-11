import { useId, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { reminders } from "../../api/endpoints";
import type { ApiError } from "../../api/errors";
import type { Reminder } from "../../api/schemas";
import { resolveImageUrl } from "../../api/urls";
import { Button } from "../../components/Button";
import { ErrorScreen } from "../../components/ErrorScreen";
import { Field, INPUT_CLASS } from "../../components/Field";
import { Icon } from "../../components/Icon";
import { IsolatedText } from "../../components/IsolatedText";
import { ReadAloudButton } from "../../components/ReadAloudButton";
import { RupeeText } from "../../components/RupeeText";
import type { ErrorAction } from "../../i18n/errorActions";
import { renderErrorText } from "../../i18n/errorCatalog";
import { localiseDigits } from "../../lib/digits";
import { buildDraftBody, countChars, isOverMessageLimit, MAX_MESSAGE_CHARS } from "../../lib/requestBuilders";
import { draftSpeech } from "../../lib/speechText";
import { useLanguage } from "../../state/LanguageProvider";
import { useOnline } from "../../state/OnlineProvider";
import { useSpeechOutput } from "../../state/useSpeechOutput";
import { asApiError } from "./asApiError";
import { reminderScreenPath } from "./DraftOptionsForm";

export interface DraftScreenProps {
  reminder: Reminder;
  /** Called with the Backend answer after a successful approve. */
  onApproved: (reminder: Reminder) => void;
}

type Busy = "save" | "approve" | "discard" | "redraft";

/**
 * One reminder draft (Requirements 13.6 to 13.12, 13.21, 13.23, 13.27): the
 * message exactly as returned in a textarea in the Reminder `direction`, a
 * code-point counter, save (PATCH), discard, and approve of this one draft
 * only after a tap. Approve saves an unsaved edit first. On any failure the
 * typed text stays in the textarea, visible and copyable.
 */
export function DraftScreen({ reminder, onApproved }: DraftScreenProps) {
  const { t, lang, urduDigits } = useLanguage();
  const { canMutate } = useOnline();
  const navigate = useNavigate();
  const speech = useSpeechOutput();
  const counterId = useId();
  const id = reminder.reminder_id;

  const [text, setText] = useState(reminder.message_text);
  const [savedText, setSavedText] = useState(reminder.message_text);
  const [busy, setBusy] = useState<Busy | undefined>(undefined);
  const busyRef = useRef(false);
  const lastRef = useRef<Busy | undefined>(undefined);
  const [textError, setTextError] = useState<string | undefined>(undefined);
  const [actionError, setActionError] = useState<ApiError | undefined>(undefined);
  const [justSaved, setJustSaved] = useState(false);

  const dirty = text !== savedText;
  const over = isOverMessageLimit(text);
  const grouped = (n: number) => localiseDigits(n.toLocaleString("en-US"), lang, { urduDigits });

  /** Runs one action at a time; the button that started it shows progress. */
  async function run(kind: Busy, action: () => Promise<void>) {
    if (busyRef.current) return;
    busyRef.current = true;
    lastRef.current = kind;
    setBusy(kind);
    setActionError(undefined);
    setJustSaved(false);
    try {
      await action();
    } catch (err) {
      setActionError(asApiError(err));
    } finally {
      busyRef.current = false;
      setBusy(undefined);
    }
  }

  /** PATCH with the text exactly as typed. False when the Backend refused it. */
  async function patch(): Promise<boolean> {
    const sent = text;
    setTextError(undefined);
    try {
      const next = await reminders.editReminder(id, sent);
      setSavedText(next.message_text);
      return true;
    } catch (err) {
      const e = asApiError(err);
      if (e.error_code !== "MESSAGE_TEXT_INVALID") throw e;
      setTextError(renderErrorText(e.error_code, lang, e, { urduDigits }));
      return false;
    }
  }

  const save = () =>
    run("save", async () => {
      if (await patch()) setJustSaved(true);
    });

  const approve = () =>
    run("approve", async () => {
      if (dirty && !(await patch())) return;
      onApproved(await reminders.approveReminder(id));
    });

  const discard = () =>
    run("discard", async () => {
      await reminders.discardReminder(id);
      navigate("/reminders");
    });

  const redraft = () =>
    run("redraft", async () => {
      await reminders.discardReminder(id);
      const next = await reminders.createDraft(
        buildDraftBody({
          customerId: reminder.customer_id,
          language: reminder.language,
          shopName: reminder.shop_name ?? "",
          includeProofNote: reminder.include_proof_note,
        }),
      );
      navigate(reminderScreenPath(next.reminder_id), { replace: true });
    });

  function onErrorAction(action: ErrorAction) {
    if (action.kind === "discard_and_redraft") void redraft();
    else if (action.kind === "open_draft") navigate(reminderScreenPath(action.reminderId));
    else if (action.kind === "retry") {
      const again = { save, approve, discard, redraft }[lastRef.current ?? "save"];
      void again();
    }
    else navigate("/reminders");
  }

  const label = (kind: Busy, idle: string, active: string) => (busy === kind ? active : idle);
  const disabled = busy !== undefined || !canMutate;

  return (
    <div className="flex flex-col gap-4" data-reminder-screen="draft">
      <h1 className="text-2xl font-bold">
        {t("reminders.draft.title")}: <IsolatedText text={reminder.customer_name} />
      </h1>
      <p className="flex items-center gap-2 text-base font-semibold" data-status-chip="draft">
        <Icon name="edit" size={20} />
        <span>{t("reminders.draft.statusDraft")}</span>
      </p>
      <dl className="grid grid-cols-[auto_1fr] gap-x-3 gap-y-1 text-base">
        <dt className="text-paper-200">{t("reminders.draft.balance")}</dt>
        <dd className="font-semibold" data-balance>
          <RupeeText paisa={reminder.balance_paisa} balance />
        </dd>
        <dt className="text-paper-200">{t("reminders.draft.oldestUnpaid")}</dt>
        <dd>
          <time
            dateTime={reminder.oldest_unpaid_date}
            dir="ltr"
            style={{ unicodeBidi: "isolate" }}
            className="tabular-nums"
          >
            {reminder.oldest_unpaid_date}
          </time>
        </dd>
      </dl>

      <Field label={t("reminders.draft.message")} hint={t("reminders.draft.messageHint")} error={textError}>
        {(control) => (
          <textarea
            {...control}
            dir={reminder.direction}
            lang={reminder.language === "urdu" ? "ur" : "ur-Latn"}
            aria-describedby={[control["aria-describedby"], counterId].filter(Boolean).join(" ")}
            rows={10}
            readOnly={busy !== undefined}
            className={`${INPUT_CLASS} py-3 text-lg leading-relaxed`}
            value={text}
            onChange={(e) => {
              setText(e.target.value);
              setJustSaved(false);
            }}
          />
        )}
      </Field>
      <p
        id={counterId}
        className={`-mt-3 flex items-center gap-2 text-sm tabular-nums ${over ? "font-semibold text-blood-300" : "text-paper-200"}`}
        data-counter
        data-over-limit={over}
      >
        {over && <Icon name="warning" size={20} />}
        <span>
          <span className="sr-only">{t("reminders.draft.counterLabel")} </span>
          {t("reminders.draft.counter", { used: grouped(countChars(text)), max: grouped(MAX_MESSAGE_CHARS) })}
        </span>
        {over && <span>{t("reminders.draft.overLimit", { max: grouped(MAX_MESSAGE_CHARS) })}</span>}
      </p>
      {dirty && (
        <p className="flex items-center gap-2 text-base text-paper-100" data-unsaved>
          <Icon name="info" size={20} />
          <span>{t("reminders.draft.unsaved")}</span>
        </p>
      )}
      {justSaved && (
        <p role="status" className="flex items-center gap-2 text-base text-paper-100">
          <Icon name="success" size={20} />
          <span>{t("reminders.draft.saved")}</span>
        </p>
      )}

      <ReadAloudButton id={id} item={draftSpeech({ ...reminder, message_text: text })} speech={speech} />

      {reminder.proof_available && reminder.proof_url !== null && (
        <figure className="flex flex-col gap-2">
          <figcaption className="text-base font-semibold">{t("reminders.draft.proofHeading")}</figcaption>
          <img
            src={resolveImageUrl(reminder.proof_url)}
            alt={t("reminders.draft.proofAlt")}
            className="max-h-96 w-full rounded-xl object-contain"
          />
        </figure>
      )}

      {actionError !== undefined && (
        <>
          <ErrorScreen error={actionError} screen="reminder" onAction={onErrorAction} disabled={disabled} />
          <p className="flex items-start gap-2 text-base text-paper-100" data-keep-text>
            <Icon name="info" size={20} className="mt-1" />
            <span>{t("reminders.draft.keepText")}</span>
          </p>
        </>
      )}
      {busy === "redraft" && (
        <p role="status" className="flex items-center gap-2 text-base">
          <Icon name="loading" size={20} />
          <span>{t("reminders.draft.redrafting")}</span>
        </p>
      )}

      <p className="text-sm text-paper-200">{t("reminders.draft.approveNote")}</p>
      <div className="flex flex-wrap gap-3">
        <Button
          variant="primary"
          icon={busy === "approve" ? "loading" : "confirm"}
          label={label("approve", t("reminders.draft.approve"), t("reminders.draft.approving"))}
          aria-busy={busy === "approve"}
          disabled={disabled}
          data-action="approve"
          onClick={() => void approve()}
        />
        <Button
          icon={busy === "save" ? "loading" : "edit"}
          label={label("save", t("reminders.draft.save"), t("reminders.draft.saving"))}
          aria-busy={busy === "save"}
          disabled={disabled}
          data-action="save"
          onClick={() => void save()}
        />
        <Button
          variant="danger"
          icon={busy === "discard" ? "loading" : "reject"}
          label={label("discard", t("reminders.draft.discard"), t("reminders.draft.discarding"))}
          aria-busy={busy === "discard"}
          disabled={disabled}
          data-action="discard"
          onClick={() => void discard()}
        />
      </div>
    </div>
  );
}
