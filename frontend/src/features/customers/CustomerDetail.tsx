import { useId, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import { getBalance } from "../../api/endpoints/balances";
import type { Balance } from "../../api/schemas";
import { Button } from "../../components/Button";
import { ErrorScreen } from "../../components/ErrorScreen";
import { INPUT_CLASS } from "../../components/Field";
import { Icon } from "../../components/Icon";
import { ReadAloudButton } from "../../components/ReadAloudButton";
import { RupeeText } from "../../components/RupeeText";
import { Skeleton } from "../../components/Skeleton";
import type { MessageKey } from "../../i18n";
import { describeBalance } from "../../lib/money";
import { balanceSpeech } from "../../lib/speechText";
import { ROUTE_PATTERNS } from "../../routes";
import { useLanguage } from "../../state/LanguageProvider";
import { useRequest } from "../../state/useRequest";
import { useSpeechOutput } from "../../state/useSpeechOutput";
import { ReminderSettingsForm } from "../reminders/ReminderSettingsForm";
import { RecordNotFound } from "../RecordNotFound";
import { EntryList } from "./EntryList";
import { asApiError } from "./errors";
import { CustomerHistory } from "./HistoryView";
import { currentMonth, MonthSummary, type YearMonth } from "./MonthSummary";
import { monthKey, recentMonths } from "./months";
import { RenameCustomerForm } from "./RenameCustomerForm";

/** The balance exactly as `GET /balances/{id}` returned it (never computed on the device). */
function BalancePanel({ balance }: { balance: Balance }) {
  const { lang, t, formatDate, formatNumber } = useLanguage();
  const speech = useSpeechOutput();
  const { kind } = describeBalance(balance.balance_paisa);
  const oldest = balance.oldest_unpaid_date;
  return (
    <section className="flex flex-col gap-2 rounded-2xl bg-night-800 p-4 text-paper-50">
      <h2 className="text-lg font-semibold">{t("customers.balanceTitle")}</h2>
      <p className="text-2xl font-bold">
        <RupeeText paisa={balance.balance_paisa} balance />
      </p>
      {kind === "clear" && (
        <p className="flex items-center gap-2 text-base text-paper-200">
          <Icon name="success" size={20} />
          <span>{t("customers.nothingDue")}</span>
        </p>
      )}
      {oldest !== null && (
        <p className="flex flex-wrap items-center gap-x-3 gap-y-1 text-base text-paper-200">
          <Icon name="clock" size={20} />
          <span>{t("customers.daysOverdue", { days: formatNumber(balance.days_overdue) })}</span>
          <span>{t("customers.unpaidSince", { date: formatDate(oldest) })}</span>
        </p>
      )}
      <ReadAloudButton id={balance.customer_id} item={balanceSpeech(balance, lang)} speech={speech} />
    </section>
  );
}

/** Month picker over the 12 months ending now, and that month's totals from `/summary` (Requirement 12.9). */
function CustomerMonth({ customerId }: { customerId: string }) {
  const { t, formatNumber } = useLanguage();
  const selectId = useId();
  const [months] = useState(() => recentMonths(currentMonth()));
  const [picked, setPicked] = useState<YearMonth>(() => months[0] as YearMonth);
  const label = (m: YearMonth) =>
    t("customers.monthName", { month: t(`customers.month.${m.month}` as MessageKey), year: formatNumber(m.year) });
  return (
    <div className="flex flex-col gap-3">
      <div className="flex flex-col gap-1">
        <label htmlFor={selectId} className="text-base font-semibold">
          {t("customers.monthLabel")}
        </label>
        <select
          id={selectId}
          className={INPUT_CLASS}
          value={monthKey(picked)}
          onChange={(e) => {
            const next = months.find((m) => monthKey(m) === e.target.value);
            if (next !== undefined) setPicked(next);
          }}
        >
          {months.map((m) => (
            <option key={monthKey(m)} value={monthKey(m)}>
              {label(m)}
            </option>
          ))}
        </select>
      </div>
      <MonthSummary
        key={monthKey(picked)}
        year={picked.year}
        month={picked.month}
        customerId={customerId}
        title={label(picked)}
      />
    </div>
  );
}

function HistorySection({ customerId }: { customerId: string }) {
  const { t } = useLanguage();
  const [open, setOpen] = useState(false);
  return (
    <section className="flex flex-col gap-3 rounded-2xl bg-night-800 p-4 text-paper-50">
      <h2 className="text-lg font-semibold">{t("customers.historyTitle")}</h2>
      <Button
        icon="clock"
        label={t(open ? "customers.historyHide" : "customers.historyShow")}
        aria-expanded={open}
        onClick={() => setOpen((o) => !o)}
      />
      {open && <CustomerHistory customerId={customerId} />}
    </section>
  );
}

/**
 * Customer detail (Requirements 12.7 to 12.9, 12.11, 12.15, 12.17, 17.3):
 * balance from the Backend, confirmed entries, rename, read-only history,
 * month totals, reminder settings and "send reminder".
 */
export function CustomerDetail() {
  const { customerId = "" } = useParams();
  const { t } = useLanguage();
  const navigate = useNavigate();
  const [renamed, setRenamed] = useState<string | null>(null);
  const balance = useRequest((signal) => getBalance(customerId, { signal }), [customerId]);
  const error = balance.status === "error" ? asApiError(balance.error) : undefined;

  if (error?.error_code === "CUSTOMER_NOT_FOUND") {
    return (
      <RecordNotFound
        title={t("customers.notFound.title")}
        body={t("customers.notFound.body")}
        to={ROUTE_PATTERNS.customers}
        backLabel={t("customers.notFound.back")}
        backIcon="customers"
      />
    );
  }

  const data = balance.data;
  const name = renamed ?? data?.customer_name;
  return (
    <div className="flex flex-col gap-5">
      <h1 className="text-2xl font-bold">
        {name === undefined ? (
          t("shell.title.customer")
        ) : (
          <span dir="auto" style={{ unicodeBidi: "isolate" }}>
            {name}
          </span>
        )}
      </h1>
      {error !== undefined && (
        <ErrorScreen
          error={error}
          screen="customer"
          onAction={(action) => (action.kind === "back" ? navigate(ROUTE_PATTERNS.customers) : balance.retry())}
        />
      )}
      {data === undefined && error === undefined && (
        <div className="rounded-2xl bg-night-800 p-4">
          <Skeleton label={t("customers.detailLoading")} lines={3} />
        </div>
      )}
      {data !== undefined && (
        <>
          <BalancePanel balance={data} />
          <Button
            icon="remind"
            variant="primary"
            label={t("customers.sendReminder")}
            onClick={() => navigate(ROUTE_PATTERNS.reminders, { state: { customerId } })}
          />
          <EntryList customerId={customerId} />
          <CustomerMonth customerId={customerId} />
          <RenameCustomerForm customerId={customerId} onRenamed={(c) => setRenamed(c.name)} />
          <HistorySection customerId={customerId} />
          <ReminderSettingsForm customerId={customerId} headingLevel={2} />
        </>
      )}
    </div>
  );
}
