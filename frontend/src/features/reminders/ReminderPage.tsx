import { useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import { reminders } from "../../api/endpoints";
import type { Reminder } from "../../api/schemas";
import { ErrorScreen } from "../../components/ErrorScreen";
import { Skeleton } from "../../components/Skeleton";
import { useLanguage } from "../../state/LanguageProvider";
import { useRequest } from "../../state/useRequest";
import { RecordNotFound } from "../RecordNotFound";
import { ApprovedScreen } from "./ApprovedScreen";
import { asApiError } from "./asApiError";
import { DraftScreen } from "./DraftScreen";

/**
 * `/reminders/:reminderId`: loads the reminder and shows the draft screen
 * for a draft, otherwise the approved screen. A new id remounts the screen.
 */
export function ReminderPage() {
  const { reminderId = "" } = useParams();
  return <ReminderLoader key={reminderId} reminderId={reminderId} />;
}

function ReminderLoader({ reminderId }: { reminderId: string }) {
  const { t } = useLanguage();
  const navigate = useNavigate();
  const load = useRequest((signal) => reminders.getReminder(reminderId, { signal }), [reminderId]);
  const [approved, setApproved] = useState<Reminder | undefined>(undefined);

  if (approved !== undefined) return <ApprovedScreen reminder={approved} />;

  if (load.status === "error") {
    const error = asApiError(load.error);
    if (error.error_code === "REMINDER_NOT_FOUND") {
      return (
        <RecordNotFound
          title={t("reminders.notFound.title")}
          body={t("reminders.notFound.body")}
          to="/reminders"
          backLabel={t("reminders.notFound.back")}
        />
      );
    }
    return (
      <div className="flex flex-col gap-4">
        <h1 className="text-2xl font-bold">{t("shell.title.reminder")}</h1>
        <p className="text-base text-paper-100">{t("reminders.loadOneFailed")}</p>
        <ErrorScreen
          error={error}
          screen="reminder"
          onAction={(action) => (action.kind === "retry" ? load.retry() : navigate("/reminders"))}
        />
      </div>
    );
  }

  if (load.status !== "success" || load.data === undefined) {
    return (
      <div className="flex flex-col gap-4" aria-busy="true">
        <h1 className="text-2xl font-bold">{t("shell.title.reminder")}</h1>
        {load.showLoading && <Skeleton label={t("reminders.loadingOne")} lines={6} />}
      </div>
    );
  }

  const reminder = load.data;
  if (reminder.status !== "draft") return <ApprovedScreen reminder={reminder} />;
  return <DraftScreen reminder={reminder} onApproved={setApproved} />;
}
