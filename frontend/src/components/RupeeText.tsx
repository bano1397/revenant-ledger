import { describeBalance } from "../lib/money";
import { useLanguage } from "../state/LanguageProvider";
import { Icon } from "./Icon";

export interface RupeeTextProps {
  /** Integer paisa from the Backend. */
  paisa: number;
  /**
   * Show the value as a balance: a negative value is an advance paid by the
   * customer, shown as the absolute amount with an icon and an "advance"
   * label, never as a bare minus sign (Requirement 7.7).
   */
  balance?: boolean;
  className?: string;
}

/** Rupee_Display in the active Language, with Urdu digits when that option is on. */
export function RupeeText({ paisa, balance = false, className = "" }: RupeeTextProps) {
  const { formatRupees, t } = useLanguage();
  const amountClass = `tabular-nums ${className}`.trim();

  if (!balance) {
    return (
      <span className={amountClass} style={{ unicodeBidi: "isolate" }}>
        {formatRupees(paisa)}
      </span>
    );
  }

  const { kind, absPaisa } = describeBalance(paisa);
  if (kind !== "advance") {
    return (
      <span className={amountClass} style={{ unicodeBidi: "isolate" }} data-balance={kind}>
        {formatRupees(absPaisa)}
      </span>
    );
  }
  return (
    <span className="inline-flex items-center gap-2" data-balance="advance">
      <Icon name="advance" size={20} />
      <span className={amountClass} style={{ unicodeBidi: "isolate" }}>
        {formatRupees(absPaisa)}
      </span>
      <span className="font-semibold">{t("components.advance")}</span>
      <span className="sr-only">{t("components.advanceHint")}</span>
    </span>
  );
}
