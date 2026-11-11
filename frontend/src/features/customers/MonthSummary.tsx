import { getSummary } from "../../api/endpoints/summary";
import type { MonthlySummary } from "../../api/schemas";
import { ErrorScreen } from "../../components/ErrorScreen";
import { RupeeText } from "../../components/RupeeText";
import { Skeleton } from "../../components/Skeleton";
import type { MessageKey } from "../../i18n";
import { useLanguage } from "../../state/LanguageProvider";
import { useRequest } from "../../state/useRequest";
import { asApiError } from "./errors";

export interface YearMonth {
  year: number;
  /** 1..12 */
  month: number;
}

/** The current calendar month on this device. */
export function currentMonth(now: Date = new Date()): YearMonth {
  return { year: now.getFullYear(), month: now.getMonth() + 1 };
}

export interface MonthSummaryProps extends YearMonth {
  customerId?: string;
  /** Heading text; defaults to "This month: {month} {year}". */
  title?: string;
}

const ROWS: ReadonlyArray<{ key: MessageKey; pick: (s: MonthlySummary) => number; balance: boolean }> = [
  { key: "customers.summaryUdhaar", pick: (s) => s.udhaar_total_paisa, balance: false },
  { key: "customers.summaryJama", pick: (s) => s.jama_total_paisa, balance: false },
  { key: "customers.summaryNet", pick: (s) => s.net_change_paisa, balance: false },
  { key: "customers.summaryOutstanding", pick: (s) => s.total_outstanding_paisa, balance: true },
];

/**
 * Month totals from `GET /summary` (Requirements 12.10, 7.8). Every number
 * is shown as the Backend returned it; nothing is added up on the device.
 */
export function MonthSummary({ year, month, customerId, title: titleOverride }: MonthSummaryProps) {
  const { t, formatNumber } = useLanguage();
  const req = useRequest((signal) => getSummary({ year, month, customerId }, { signal }), [year, month, customerId]);
  const title =
    titleOverride ??
    t("customers.summaryTitle", {
      month: t(`customers.month.${month}` as MessageKey),
      year: formatNumber(year),
    });
  return (
    <section aria-label={title} className="flex flex-col gap-3 rounded-2xl bg-night-800 p-4 text-paper-50">
      <h2 className="text-lg font-semibold">{title}</h2>
      {req.status === "error" ? (
        <ErrorScreen
          error={asApiError(req.error)}
          screen="customers"
          onAction={() => req.retry()}
        />
      ) : req.data === undefined ? (
        <Skeleton label={t("customers.summaryLoading")} lines={4} />
      ) : (
        <dl className="grid grid-cols-1 gap-2 sm:grid-cols-2">
          {ROWS.map((row) => (
            <div key={row.key} className="flex flex-col">
              <dt className="text-sm text-paper-200">{t(row.key)}</dt>
              <dd className="text-lg font-semibold">
                <RupeeText paisa={row.pick(req.data as MonthlySummary)} balance={row.balance} />
              </dd>
            </div>
          ))}
        </dl>
      )}
    </section>
  );
}
