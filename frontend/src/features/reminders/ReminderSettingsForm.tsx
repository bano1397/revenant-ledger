import { useEffect, useId, useRef, useState } from "react";
import { reminders } from "../../api/endpoints";
import type { ReminderSettings } from "../../api/schemas";
import { Button, FOCUS_RING } from "../../components/Button";
import { Field, INPUT_CLASS } from "../../components/Field";
import { Icon } from "../../components/Icon";
import { IsolatedText } from "../../components/IsolatedText";
import { Skeleton } from "../../components/Skeleton";
import { renderErrorText } from "../../i18n/errorCatalog";
import { useLanguage } from "../../state/LanguageProvider";
import { useOnline } from "../../state/OnlineProvider";
import { useRequest } from "../../state/useRequest";
import { asApiError } from "./asApiError";

export interface ReminderSettingsFormProps {
  customerId: string;
  /** Called with the Backend answer after a successful save. */
  onSaved?: (settings: ReminderSettings) => void;
  /** Heading level of the section title inside the host screen (default 3). */
  headingLevel?: 2 | 3 | 4;
}

/**
 * `do_not_remind` and phone of one customer (Requirements 13.2, 13.3, 13.27).
 * Changes are sent with PUT only after "save"; the phone text goes unchanged
 * for the Backend to validate (an empty field means "no phone", sent as null).
 */
export function ReminderSettingsForm({ customerId, onSaved, headingLevel = 3 }: ReminderSettingsFormProps) {
  const H = `h${headingLevel}` as const;
  const { t, lang, urduDigits } = useLanguage();
  const { canMutate } = useOnline();
  const headingId = useId();
  const load = useRequest((signal) => reminders.getReminderSettings(customerId, { signal }), [customerId]);
  const [saved, setSaved] = useState<ReminderSettings | undefined>(undefined);
  const [doNotRemind, setDoNotRemind] = useState(false);
  const [phone, setPhone] = useState("");
  const [pending, setPending] = useState(false);
  const pendingRef = useRef(false);
  const [phoneError, setPhoneError] = useState<string | undefined>(undefined);
  const [saveError, setSaveError] = useState<string | undefined>(undefined);
  const [justSaved, setJustSaved] = useState(false);

  useEffect(() => {
    if (load.status !== "success" || load.data === undefined) return;
    setSaved(load.data);
    setDoNotRemind(load.data.do_not_remind);
    setPhone(load.data.phone ?? "");
  }, [load.status, load.data]);

  const errorText = (code: string) => renderErrorText(code, lang, {}, { urduDigits });

  async function save() {
    if (pendingRef.current) return;
    pendingRef.current = true;
    setPending(true);
    setPhoneError(undefined);
    setSaveError(undefined);
    setJustSaved(false);
    try {
      const next = await reminders.putReminderSettings(customerId, {
        do_not_remind: doNotRemind,
        phone: phone === "" ? null : phone,
      });
      setSaved(next);
      setDoNotRemind(next.do_not_remind);
      setPhone(next.phone ?? "");
      setJustSaved(true);
      onSaved?.(next);
    } catch (error) {
      const err = asApiError(error);
      if (err.error_code === "INVALID_PHONE") setPhoneError(errorText(err.error_code));
      else setSaveError(errorText(err.error_code));
    } finally {
      pendingRef.current = false;
      setPending(false);
    }
  }

  if (saved === undefined) {
    if (load.status === "error") {
      return (
        <section aria-labelledby={headingId} className="flex flex-col gap-3">
          <H id={headingId} className="text-lg font-semibold">{t("reminders.settings.heading")}</H>
          <p role="alert" className="flex items-start gap-2 text-base text-blood-300">
            <Icon name="alert" size={20} className="mt-1" />
            <span>
              {t("reminders.settings.loadFailed")} {errorText(asApiError(load.error).error_code)}
            </span>
          </p>
          <Button icon="retry" label={t("reminders.settings.retry")} onClick={load.retry} />
        </section>
      );
    }
    return (
      <section aria-labelledby={headingId} className="flex flex-col gap-3">
        <H id={headingId} className="text-lg font-semibold">{t("reminders.settings.heading")}</H>
        <Skeleton label={t("reminders.settings.loading")} lines={2} />
      </section>
    );
  }

  return (
    <section aria-labelledby={headingId} className="flex flex-col gap-3" data-settings-for={customerId}>
      <H id={headingId} className="text-lg font-semibold">{t("reminders.settings.heading")}</H>
      <div className="rounded-lg bg-night-900 p-3 text-base text-paper-100" data-saved-settings>
        <p className="font-semibold">{t("reminders.settings.savedTitle")}</p>
        <p>{saved.do_not_remind ? t("reminders.settings.savedRemindOff") : t("reminders.settings.savedRemindOn")}</p>
        <p data-saved-phone>
          {saved.phone === null ? (
            t("reminders.settings.savedNoPhone")
          ) : (
            <>
              {t("reminders.settings.savedPhone")} <IsolatedText text={saved.phone} />
            </>
          )}
        </p>
      </div>
      <label className="flex min-h-12 cursor-pointer items-center gap-3 text-base">
        <input
          type="checkbox"
          className={`h-6 w-6 shrink-0 accent-lantern-400 ${FOCUS_RING}`}
          checked={doNotRemind}
          onChange={(e) => setDoNotRemind(e.target.checked)}
        />
        <span>{t("reminders.settings.doNotRemind")}</span>
      </label>
      <Field
        label={t("reminders.settings.phone")}
        hint={t("reminders.settings.phoneHint")}
        error={phoneError}
        errorLabel={t("reminders.settings.errorLabel")}
      >
        {(control) => (
          <input
            {...control}
            type="tel"
            inputMode="tel"
            autoComplete="off"
            className={INPUT_CLASS}
            value={phone}
            onChange={(e) => setPhone(e.target.value)}
          />
        )}
      </Field>
      {saveError !== undefined && (
        <p role="alert" className="flex items-start gap-2 text-base text-blood-300">
          <Icon name="alert" size={20} className="mt-1" />
          <span>{saveError}</span>
        </p>
      )}
      {justSaved && (
        <p role="status" className="flex items-center gap-2 text-base text-paper-100">
          <Icon name="success" size={20} />
          <span>{t("reminders.settings.saved")}</span>
        </p>
      )}
      <Button
        icon={pending ? "loading" : "confirm"}
        label={pending ? t("reminders.settings.saving") : t("reminders.settings.save")}
        aria-busy={pending}
        disabled={pending || !canMutate}
        onClick={() => void save()}
      />
    </section>
  );
}
