import { useCallback, useId, useState, type KeyboardEvent } from "react";
import { useLocation, useNavigate } from "react-router-dom";
import { reminders } from "../../api/endpoints";
import { loadAll } from "../../api/paging";
import type { Candidate, ReminderSettings } from "../../api/schemas";
import { Button, FOCUS_RING } from "../../components/Button";
import { Icon } from "../../components/Icon";
import { IsolatedText } from "../../components/IsolatedText";
import { RupeeText } from "../../components/RupeeText";
import { Skeleton } from "../../components/Skeleton";
import { renderErrorText } from "../../i18n/errorCatalog";
import { useLanguage } from "../../state/LanguageProvider";
import { useRequest } from "../../state/useRequest";
import { asApiError } from "./asApiError";
import { DraftOptionsForm, reminderScreenPath } from "./DraftOptionsForm";
import { HistoryTab } from "./HistoryTab";
import { ReminderSettingsForm } from "./ReminderSettingsForm";
import { DemoSampleNote } from "../../components/DemoBadge";

/** Router state another screen may pass to open the form for one customer. */
export interface RemindersRouteState {
  customerId?: string;
}

function customerIdFromState(state: unknown): string | undefined {
  if (typeof state !== "object" || state === null) return undefined;
  const id = (state as RemindersRouteState).customerId;
  return typeof id === "string" && id !== "" ? id : undefined;
}

type RemindersTab = "candidates" | "history";

/**
 * Reminders screen (Requirements 13.1 to 13.5, 13.22, 13.25 to 13.27): two
 * tabs. "Customers who owe" lists candidates in Backend order (oldest debts
 * first) with their reminder settings and the draft options form; "History"
 * lists approved reminders and drafts. Nothing goes to a customer from here.
 */
export function RemindersPage() {
  const { t } = useLanguage();
  const [tab, setTabState] = useState<RemindersTab>("candidates");
  const [historySeen, setHistorySeen] = useState(false);
  const setTab = (k: RemindersTab) => {
    setTabState(k);
    if (k === "history") setHistorySeen(true);
  };
  const baseId = useId();
  const tabs: RemindersTab[] = ["candidates", "history"];
  const tabId = (k: RemindersTab) => `${baseId}-tab-${k}`;
  const panelId = (k: RemindersTab) => `${baseId}-panel-${k}`;
  function onTabKey(e: KeyboardEvent<HTMLButtonElement>) {
    if (!["ArrowLeft", "ArrowRight", "Home", "End"].includes(e.key)) return;
    e.preventDefault();
    const next = tab === "candidates" ? "history" : "candidates";
    const target = e.key === "Home" ? "candidates" : e.key === "End" ? "history" : next;
    setTab(target);
    document.getElementById(tabId(target))?.focus();
  }
  return (
    <div className="flex flex-col gap-4">
      <h1 className="text-2xl font-bold">{t("shell.title.reminders")}</h1>
      <DemoSampleNote />
      <p className="text-base text-paper-100">{t("reminders.intro")}</p>
      <div role="tablist" aria-label={t("reminders.tabs.label")} className="flex gap-2 border-b-2 border-night-600">
        {tabs.map((k) => {
          const selected = tab === k;
          return (
            <button
              key={k}
              id={tabId(k)}
              type="button"
              role="tab"
              aria-selected={selected}
              aria-controls={panelId(k)}
              tabIndex={selected ? 0 : -1}
              onClick={() => setTab(k)}
              onKeyDown={onTabKey}
              className={`-mb-0.5 inline-flex min-h-12 min-w-12 items-center gap-2 border-b-4 px-4 text-base font-semibold ${FOCUS_RING} ${
                selected ? "border-lantern-300 text-paper-50" : "border-transparent text-paper-200"
              }`}
              data-tab={k}
            >
              <Icon name={k === "candidates" ? "customers" : "clock"} size={20} />
              <span>{k === "candidates" ? t("reminders.tabs.candidates") : t("reminders.tabs.history")}</span>
            </button>
          );
        })}
      </div>
      {/* The candidates panel stays mounted so an open form keeps its input; history loads on first open. */}
      <div
        role="tabpanel"
        id={panelId("candidates")}
        aria-labelledby={tabId("candidates")}
        hidden={tab !== "candidates"}
        className={tab === "candidates" ? "flex flex-col gap-4" : "hidden"}
      >
        <CandidatesPanel />
      </div>
      {historySeen && (
        <div
          role="tabpanel"
          id={panelId("history")}
          aria-labelledby={tabId("history")}
          hidden={tab !== "history"}
          className={tab === "history" ? "flex flex-col gap-4" : "hidden"}
        >
          <h2 className="text-xl font-semibold">{t("reminders.history.heading")}</h2>
          <HistoryTab />
        </div>
      )}
    </div>
  );
}

function CandidatesPanel() {
  const { t, lang, urduDigits } = useLanguage();
  const location = useLocation();
  const [selectedId] = useState(() => customerIdFromState(location.state));
  const [openFor, setOpenFor] = useState<string | undefined>(selectedId);
  const [savedSettings, setSavedSettings] = useState<Record<string, ReminderSettings>>({});
  const listHeadingId = useId();

  const list = useRequest(
    (signal) => loadAll((limit, offset) => reminders.listCandidates({ limit, offset }, { signal })),
    [],
  );

  const onSaved = useCallback((s: ReminderSettings) => {
    setSavedSettings((prev) => ({ ...prev, [s.customer_id]: s }));
    if (s.do_not_remind) setOpenFor((id) => (id === s.customer_id ? undefined : id));
  }, []);

  let body;
  if (list.status === "error") {
    const code = asApiError(list.error).error_code;
    body = (
      <section role="alert" className="flex flex-col gap-3 rounded-2xl bg-night-800 p-4" data-state="error">
        <p className="flex items-start gap-3 text-lg font-semibold">
          <Icon name="alert" size={24} className="mt-1" />
          <span>{t("reminders.loadFailed")}</span>
        </p>
        <p className="text-base text-paper-100">{renderErrorText(code, lang, {}, { urduDigits })}</p>
        <Button variant="primary" icon="retry" label={t("reminders.tryAgain")} onClick={list.retry} />
      </section>
    );
  } else if (list.status !== "success" || list.data === undefined) {
    body = list.showLoading ? <Skeleton label={t("reminders.loading")} lines={4} /> : <div aria-busy="true" />;
  } else if (list.data.items.length === 0) {
    body = (
      <p role="status" className="flex items-start gap-3 rounded-2xl bg-night-800 p-4 text-lg" data-state="empty">
        <Icon name="ghost" size={28} className="gk-decor text-lantern-300" />
        <span>{t("reminders.empty")}</span>
      </p>
    );
  } else {
    const items = list.data.items;
    const missing = selectedId !== undefined && !items.some((c) => c.customer_id === selectedId);
    body = (
      <>
        {missing && (
          <p role="status" className="flex items-start gap-2 text-base text-paper-100">
            <Icon name="info" size={20} className="mt-1" />
            <span>{t("reminders.selectedMissing")}</span>
          </p>
        )}
        <ul className="flex flex-col gap-4" aria-labelledby={listHeadingId}>
          {items.map((c) => (
            <CandidateCard
              key={c.customer_id}
              candidate={c}
              saved={savedSettings[c.customer_id]}
              formOpen={openFor === c.customer_id}
              onOpenForm={() => setOpenFor(c.customer_id)}
              onCloseForm={() => setOpenFor(undefined)}
              onSaved={onSaved}
            />
          ))}
        </ul>
      </>
    );
  }

  return (
    <>
      <h2 id={listHeadingId} className="text-xl font-semibold">{t("reminders.listHeading")}</h2>
      {body}
    </>
  );
}

interface CandidateCardProps {
  candidate: Candidate;
  /** Settings saved on this screen; they win over the candidate flags loaded earlier. */
  saved: ReminderSettings | undefined;
  formOpen: boolean;
  onOpenForm: () => void;
  onCloseForm: () => void;
  onSaved: (s: ReminderSettings) => void;
}

function CandidateCard({ candidate: c, saved, formOpen, onOpenForm, onCloseForm, onSaved }: CandidateCardProps) {
  const { t, formatNumber } = useLanguage();
  const navigate = useNavigate();
  const doNotRemind = saved?.do_not_remind ?? c.do_not_remind;
  const hasPhone = saved?.has_phone ?? c.has_phone;
  // Turning "do not remind" on discards open drafts on the Backend.
  const openDraftId = saved?.do_not_remind === true ? null : c.open_draft_id;
  const showForm = formOpen && !doNotRemind;
  const reasonId = useId();

  return (
    <li className="flex flex-col gap-3 rounded-2xl bg-night-800 p-4" data-candidate={c.customer_id}>
      <h3 className="text-xl font-semibold">
        <IsolatedText text={c.customer_name} />
      </h3>
      <dl className="grid grid-cols-[auto_1fr] gap-x-3 gap-y-1 text-base">
        <dt className="text-paper-200">{t("reminders.balanceLabel")}</dt>
        <dd className="font-semibold">
          <RupeeText paisa={c.balance_paisa} balance />
        </dd>
        <dt className="text-paper-200">{t("reminders.oldestUnpaid")}</dt>
        <dd>
          <time dateTime={c.oldest_unpaid_date} dir="ltr" style={{ unicodeBidi: "isolate" }} className="tabular-nums">
            {c.oldest_unpaid_date}
          </time>
        </dd>
      </dl>
      <ul className="flex flex-wrap gap-x-4 gap-y-2 text-base">
        <li className="flex items-center gap-2" data-flag="overdue">
          <Icon name="clock" size={20} />
          <span>{t("reminders.daysOverdue", { days: formatNumber(c.days_overdue) })}</span>
        </li>
        {c.proof_available && (
          <li className="flex items-center gap-2" data-flag="proof">
            <Icon name="lantern" size={20} className="text-lantern-300" />
            <span>{t("reminders.proof")}</span>
          </li>
        )}
        {!hasPhone && (
          <li className="flex items-center gap-2" data-flag="no-phone">
            <Icon name="warning" size={20} />
            <span>{t("reminders.noPhone")}</span>
          </li>
        )}
        {doNotRemind && (
          <li className="flex items-center gap-2 font-semibold" data-flag="do-not-remind">
            <Icon name="lock" size={20} />
            <span>{t("reminders.doNotRemind")}</span>
          </li>
        )}
      </ul>
      {doNotRemind && (
        <p id={reasonId} className="flex items-start gap-2 text-base text-paper-100">
          <Icon name="lock" size={20} className="mt-1" />
          <span>{t("reminders.doNotRemindReason")}</span>
        </p>
      )}
      <div className="flex flex-wrap gap-3">
        {openDraftId !== null && (
          <Button
            variant="primary"
            icon="next"
            label={t("reminders.openDraft")}
            onClick={() => navigate(reminderScreenPath(openDraftId))}
          />
        )}
        {!showForm && (
          <Button
            icon="remind"
            label={t("reminders.writeReminder")}
            disabled={doNotRemind}
            aria-describedby={doNotRemind ? reasonId : undefined}
            onClick={onOpenForm}
          />
        )}
      </div>
      {showForm && <DraftOptionsForm customerId={c.customer_id} onClose={onCloseForm} />}
      <ReminderSettingsForm customerId={c.customer_id} onSaved={onSaved} headingLevel={4} />
    </li>
  );
}
