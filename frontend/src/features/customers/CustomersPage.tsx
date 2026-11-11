import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { listBalances } from "../../api/endpoints/balances";
import { SHOW_MORE_STEP } from "../../api/paging";
import { Button } from "../../components/Button";
import { ErrorScreen } from "../../components/ErrorScreen";
import { Icon } from "../../components/Icon";
import { Skeleton } from "../../components/Skeleton";
import { filterWindow } from "../../lib/filterWindow";
import { useLanguage } from "../../state/LanguageProvider";
import { useRequest } from "../../state/useRequest";
import { useSpeechOutput } from "../../state/useSpeechOutput";
import { AddCustomerForm } from "./AddCustomerForm";
import { BalanceCard } from "./BalanceCard";
import { CustomerSearch } from "./CustomerSearch";
import { asApiError } from "./errors";
import { currentMonth, MonthSummary } from "./MonthSummary";
import { DemoSampleNote } from "../../components/DemoBadge";

const SKELETON_CARDS = 3;

/**
 * Customers screen (Requirement 12): the month summary from `/summary`, the
 * balances of `GET /balances` in Backend order with a client-side "show
 * more" window (F1), device-only search, and "add customer".
 */
export function CustomersPage() {
  const { t } = useLanguage();
  const navigate = useNavigate();
  const speech = useSpeechOutput();
  const [query, setQuery] = useState("");
  const [shown, setShown] = useState(SHOW_MORE_STEP);
  const [month] = useState(currentMonth);
  const balances = useRequest((signal) => listBalances({ signal }), []);
  const items = balances.data;
  const view = items === undefined ? undefined : filterWindow(items, query, shown, items.length);

  return (
    <div className="flex flex-col gap-5">
      <h1 className="text-2xl font-bold">{t("shell.title.customers")}</h1>
      <DemoSampleNote />
      <MonthSummary year={month.year} month={month.month} />
      <AddCustomerForm onAdded={() => balances.run()} />

      {balances.status === "error" && (
        <ErrorScreen
          error={asApiError(balances.error)}
          screen="customers"
          onAction={() => balances.retry()}
        />
      )}

      {items === undefined && balances.status !== "error" && (
        <ul className="flex flex-col gap-3">
          {Array.from({ length: SKELETON_CARDS }, (_, i) => (
            <li key={i} className="rounded-2xl bg-night-800 p-4">
              <Skeleton label={t("customers.loadingList")} lines={3} />
            </li>
          ))}
        </ul>
      )}

      {items !== undefined && items.length === 0 && (
        <section className="flex flex-col items-center gap-4 rounded-2xl bg-night-800 p-6 text-center text-paper-50">
          <Icon name="ghost" size={48} />
          <p className="text-lg">{t("customers.empty")}</p>
          <Button icon="camera" label={t("customers.scanFirst")} variant="primary" onClick={() => navigate("/")} />
        </section>
      )}

      {items !== undefined && items.length > 0 && view !== undefined && (
        <section aria-label={t("customers.listLabel")} className="flex flex-col gap-3">
          <CustomerSearch value={query} onChange={setQuery} />
          {view.noMatch && (
            <div role="status" className="flex flex-col gap-1 text-base text-paper-200">
              <p className="flex items-center gap-2">
                <Icon name="search" size={20} />
                <span>{t("customers.noMatch")}</span>
              </p>
              {view.moreHint && <p>{t("customers.moreHint")}</p>}
            </div>
          )}
          <ul aria-label={t("customers.listLabel")} className="flex flex-col gap-3">
            {view.visible.map((b) => (
              <li key={b.customer_id}>
                <BalanceCard balance={b} speech={speech} />
              </li>
            ))}
          </ul>
          {view.hasMore && (
            <Button icon="next" label={t("action.showMore")} onClick={() => setShown(view.next)} />
          )}
        </section>
      )}
    </div>
  );
}
