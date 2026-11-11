import { Link } from "react-router-dom";
import type { Balance } from "../../api/schemas";
import { FOCUS_RING } from "../../components/Button";
import { Icon } from "../../components/Icon";
import { ReadAloudButton } from "../../components/ReadAloudButton";
import { RupeeText } from "../../components/RupeeText";
import { describeBalance } from "../../lib/money";
import { balanceSpeech } from "../../lib/speechText";
import { useLanguage } from "../../state/LanguageProvider";
import type { SpeechOutput } from "../../state/useSpeechOutput";

export interface BalanceCardProps {
  balance: Balance;
  /** The one Speech_Output of the screen (Requirement 6.9). */
  speech: SpeechOutput;
}

/**
 * One customer balance exactly as the Backend returned it (Requirements 12.2
 * to 12.4, 7.7, 7.8). Days overdue and the date appear only when
 * `oldest_unpaid_date` is set. The card links to the customer detail.
 */
export function BalanceCard({ balance, speech }: BalanceCardProps) {
  const { lang, t, formatDate, formatNumber } = useLanguage();
  const { kind } = describeBalance(balance.balance_paisa);
  const oldest = balance.oldest_unpaid_date;
  return (
    <article
      data-customer-id={balance.customer_id}
      className="flex flex-col gap-3 rounded-2xl bg-night-800 p-4 text-paper-50"
    >
      <Link
        to={`/customers/${encodeURIComponent(balance.customer_id)}`}
        className={`flex min-h-12 flex-col gap-1 rounded-lg ${FOCUS_RING}`}
      >
        <span dir="auto" className="text-lg font-semibold" style={{ unicodeBidi: "isolate" }}>
          {balance.customer_name}
        </span>
        <span className="text-xl font-bold">
          <RupeeText paisa={balance.balance_paisa} balance />
        </span>
        {kind === "clear" && (
          <span className="flex items-center gap-2 text-base text-paper-200" data-status="clear">
            <Icon name="success" size={20} />
            <span>{t("customers.nothingDue")}</span>
          </span>
        )}
        {oldest !== null && (
          <span className="flex flex-wrap items-center gap-x-3 gap-y-1 text-base text-paper-200" data-status="overdue">
            <Icon name="clock" size={20} />
            <span>{t("customers.daysOverdue", { days: formatNumber(balance.days_overdue) })}</span>
            <span>{t("customers.unpaidSince", { date: formatDate(oldest) })}</span>
          </span>
        )}
      </Link>
      <ReadAloudButton id={balance.customer_id} item={balanceSpeech(balance, lang)} speech={speech} />
    </article>
  );
}
