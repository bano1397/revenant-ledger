import { useNavigate } from "react-router-dom";
import type { Arithmetic, Page } from "../../api/schemas";
import { Button } from "../../components/Button";
import { Icon } from "../../components/Icon";
import { RupeeText } from "../../components/RupeeText";
import { ROUTE_PATTERNS } from "../../routes";
import { useLanguage } from "../../state/LanguageProvider";

/** Written total, computed total and difference with a warning icon and text (Requirement 10.26). */
export function ArithmeticPanel({ arithmetic }: { arithmetic: Arithmetic }) {
  const { t } = useLanguage();
  if (!arithmetic.mismatch) return null;
  const items = [
    ["review.arithmetic.written", arithmetic.written_total_paisa],
    ["review.arithmetic.computed", arithmetic.computed_total_paisa],
    ["review.arithmetic.difference", Math.abs(arithmetic.difference_paisa)],
  ] as const;
  return (
    <section
      data-arithmetic="mismatch"
      aria-labelledby="review-arithmetic-title"
      className="flex flex-col gap-3 rounded-2xl border-2 border-lantern-400 bg-night-800 p-4"
    >
      <h2 id="review-arithmetic-title" className="flex items-center gap-2 text-lg font-bold">
        <Icon name="warning" />
        <span>{t("review.arithmetic.title")}</span>
      </h2>
      <dl className="grid grid-cols-1 gap-2 sm:grid-cols-3">
        {items.map(([key, paisa]) => (
          <div key={key} className="flex flex-col">
            <dt className="text-sm text-paper-200">{t(key)}</dt>
            <dd className="text-lg font-semibold">
              <RupeeText paisa={paisa} />
            </dd>
          </div>
        ))}
      </dl>
    </section>
  );
}

/** "Page finished" at `reviewed`, with `row_counts` and the next steps (Requirement 10.31). */
export function PageFinished({ page }: { page: Page }) {
  const { t, formatNumber } = useLanguage();
  const navigate = useNavigate();
  const confirmed = page.row_counts.confirmed ?? 0;
  const rejected = page.row_counts.rejected ?? 0;
  return (
    <section
      data-page-finished="true"
      aria-labelledby="review-finished-title"
      className="flex flex-col gap-3 rounded-2xl border-2 border-paper-200 bg-night-800 p-4"
    >
      <h2 id="review-finished-title" className="flex items-center gap-2 text-xl font-bold">
        <Icon name="success" />
        <span>{t("review.finished.title")}</span>
      </h2>
      <p data-finished-counts="true">
        {t("review.finished.counts", { confirmed: formatNumber(confirmed), rejected: formatNumber(rejected) })}
      </p>
      <div className="flex flex-wrap gap-3">
        <Button
          icon="camera"
          variant="primary"
          label={t("review.finished.scanNext")}
          onClick={() => navigate(ROUTE_PATTERNS.capture)}
        />
        <Button icon="customers" label={t("review.finished.customers")} onClick={() => navigate(ROUTE_PATTERNS.customers)} />
      </div>
    </section>
  );
}
