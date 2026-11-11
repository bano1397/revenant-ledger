import { ArrowDownToLine, ArrowUpFromLine } from "lucide-react";
import { useMemo, useState, type CSSProperties, type ReactNode } from "react";
import type { EntryType, PageRow, RowStatus } from "../../api/schemas";
import { resolveImageUrl } from "../../api/urls";
import { Icon, type IconName } from "../../components/Icon";
import { IsolatedText } from "../../components/IsolatedText";
import { ReadAloudButton } from "../../components/ReadAloudButton";
import { RupeeText } from "../../components/RupeeText";
import type { MessageKey } from "../../i18n";
import { fieldDisplay } from "../../lib/fieldDisplay";
import { FIELD_KEYS, type FieldKey } from "../../lib/lantern";
import { cardSpeech } from "../../lib/speechText";
import { useLanguage } from "../../state/LanguageProvider";
import { ackKey } from "../../state/useAckStore";
import { useReview } from "./ReviewContext";

/** DOM id of a Page_Card, used for `location.state.scrollToRowId` and the Ink_Lift targets. */
export function cardDomId(rowId: string): string {
  return `row-card-${rowId}`;
}

export const FIELD_LABEL: Record<FieldKey, MessageKey> = {
  date: "review.field.date",
  customer: "review.field.customer",
  item: "review.field.item",
  amount_paisa: "review.field.amount_paisa",
  type: "review.field.type",
};

const STATUS_CHIP: Record<RowStatus, { icon: IconName; label: MessageKey; className: string }> = {
  proposed: { icon: "clock", label: "review.status.proposed", className: "border-lantern-500 text-lantern-200" },
  confirmed: { icon: "success", label: "review.status.confirmed", className: "border-emerald-500 text-emerald-200" },
  rejected: { icon: "reject", label: "review.status.rejected", className: "border-blood-600 text-paper-100" },
};

/** Reader warnings with a translation; any other text is shown as the Backend sent it. */
const KNOWN_WARNINGS: Readonly<Record<string, MessageKey>> = {
  "line location unknown": "review.warning.locationUnknown",
};

export function StatusChip({ status }: { status: RowStatus }) {
  const { t } = useLanguage();
  const chip = STATUS_CHIP[status];
  return (
    <span
      data-status-chip={status}
      className={`inline-flex min-h-8 items-center gap-2 rounded-full border-2 px-3 text-sm font-semibold ${chip.className}`}
    >
      <Icon name={chip.icon} size={18} />
      <span>{t(chip.label)}</span>
    </span>
  );
}

/** Entry type with its icon and label (Requirement 4.17): up = credit given, down = payment received. */
export function EntryTypeLabel({ type }: { type: EntryType }) {
  const { t } = useLanguage();
  const Glyph = type === "udhaar" ? ArrowUpFromLine : ArrowDownToLine;
  return (
    <span className="inline-flex items-center gap-2" data-entry-type={type}>
      <Glyph aria-hidden="true" focusable="false" size={20} className="pointer-events-none shrink-0" />
      <span>{t(type === "udhaar" ? "entryType.udhaar" : "entryType.jama")}</span>
    </span>
  );
}

/**
 * The value of one field as the Backend returned it (Requirements 10.6,
 * 10.7, 10.32). An unclear field shows only the word "unclear", never a
 * value; a field without a value shows "not available", never a default.
 */
export function FieldValue({ row, field }: { row: PageRow; field: FieldKey }) {
  const { lang, urduDigits, t } = useLanguage();
  const display = fieldDisplay(row.fields[field], field, lang, { urduDigits });
  if (display.kind === "unclear") {
    return (
      <span data-unclear="true" className="inline-flex items-center gap-2 font-semibold text-lantern-300">
        <Icon name="lantern" size={20} />
        <span>{t("field.unclear")}</span>
      </span>
    );
  }
  if (display.kind === "empty") {
    return (
      <span data-empty="true" className="text-paper-200">
        {t("common.notAvailable")}
      </span>
    );
  }
  const current = row.fields[field].current;
  if (field === "amount_paisa" && typeof current === "number") return <RupeeText paisa={current} />;
  if (field === "type" && (current === "udhaar" || current === "jama")) return <EntryTypeLabel type={current} />;
  if (field === "date") return <span style={{ unicodeBidi: "isolate" }}>{display.text}</span>;
  return <IsolatedText text={display.text} />;
}

function CropImage({ path, lineNumber }: { path: string; lineNumber: number }) {
  const { t, formatNumber } = useLanguage();
  const src = useMemo(() => {
    try {
      return resolveImageUrl(path);
    } catch {
      return undefined;
    }
  }, [path]);
  const [failed, setFailed] = useState(false);
  if (src === undefined || failed) {
    return (
      <p data-crop="unavailable" className="flex items-start gap-2 rounded-lg bg-night-900 p-3 text-paper-100">
        <Icon name="info" size={20} className="mt-1" />
        <span>{t("review.cropUnavailable")}</span>
      </p>
    );
  }
  return (
    <img
      src={src}
      alt={t("review.cropAlt", { n: formatNumber(lineNumber) })}
      className="block h-auto max-h-32 w-full rounded-lg bg-paper-50 object-contain"
      onError={() => setFailed(true)}
    />
  );
}

export interface PageCardProps {
  row: PageRow;
  /**
   * Wraps the display of one field. Task 8.2 uses it for LanternField and the
   * FieldEditor (pencil button, inline editor); it receives the default
   * `FieldValue` node and must not show an unclear value.
   */
  renderField?: (field: FieldKey, value: ReactNode) => ReactNode;
  /** Customer-resolution panel, shown after the fields (task 8.3). */
  customerPanel?: ReactNode;
  /** Confirm / reject / restore buttons, undo text, AckStep and inline errors (task 8.2). */
  actions?: ReactNode;
  /** Extra classes and style on the card, for the Ink_Lift card fade (task 8.5). */
  className?: string;
  style?: CSSProperties;
}

/**
 * One Page_Row as a card (Requirements 10.4 to 10.9, 10.19, 6.2): crop,
 * five fields, status, warnings, missing-field markers and read aloud.
 * Display only; the extension props add editing and actions.
 */
export function PageCard({ row, renderField, customerPanel, actions, className = "", style }: PageCardProps) {
  const { lang, t, formatNumber } = useLanguage();
  const { acks, speech } = useReview();
  const headingId = `${cardDomId(row.row_id)}-title`;
  const missing = new Set(row.missing_fields);
  const acked = useMemo(
    () =>
      new Set(
        FIELD_KEYS.filter((f) => acks.isAcknowledged(row.row_id, f)).map((f) => ackKey(row.row_id, f)),
      ),
    [acks, row.row_id],
  );
  const spoken = useMemo(() => cardSpeech(row, lang, acked), [row, lang, acked]);
  return (
    <article
      id={cardDomId(row.row_id)}
      tabIndex={-1}
      aria-labelledby={headingId}
      data-row-id={row.row_id}
      data-status={row.status}
      className={`flex flex-col gap-4 rounded-2xl border-2 border-night-600 bg-night-800 p-4 text-paper-50 ${className}`.trim()}
      style={style}
    >
      <header className="flex flex-wrap items-center justify-between gap-2">
        <h2 id={headingId} className="text-xl font-bold">
          {t("review.line", { n: formatNumber(row.line_number) })}
        </h2>
        <StatusChip status={row.status} />
      </header>
      <CropImage key={row.crop_url} path={row.crop_url} lineNumber={row.line_number} />
      <dl className="grid grid-cols-1 gap-3 sm:grid-cols-2">
        {FIELD_KEYS.map((field) => {
          const value = <FieldValue row={row} field={field} />;
          return (
            <div key={field} data-field={field} className="flex flex-col gap-1">
              <dt className="text-sm text-paper-200">{t(FIELD_LABEL[field])}</dt>
              <dd className="flex flex-wrap items-center gap-2 text-lg">
                {renderField ? renderField(field, value) : value}
                {missing.has(field) && (
                  <span
                    data-missing="true"
                    className="inline-flex items-center gap-1 rounded-full bg-lantern-400 px-2 text-sm font-semibold text-ink-900"
                  >
                    <Icon name="alert" size={16} />
                    <span>{t("review.needsAnswer")}</span>
                  </span>
                )}
              </dd>
            </div>
          );
        })}
      </dl>
      {(row.warnings.length > 0 || row.duplicate_of_entry_ids.length > 0) && (
        <ul className="flex flex-col gap-2" data-warnings="true">
          {row.duplicate_of_entry_ids.length > 0 && (
            <li data-warning="duplicate" className="flex items-start gap-2 text-lantern-200">
              <Icon name="warning" size={20} className="mt-1" />
              <span>{t("review.duplicate")}</span>
            </li>
          )}
          {row.warnings.map((warning, i) => {
            const known = KNOWN_WARNINGS[warning.trim().toLowerCase()];
            return (
              <li key={`${i}-${warning}`} data-warning="reader" className="flex items-start gap-2 text-lantern-200">
                <Icon name="warning" size={20} className="mt-1" />
                {known !== undefined ? (
                  <span>{t(known)}</span>
                ) : (
                  <span className="flex flex-wrap gap-1">
                    <span>{t("review.warning.other")}</span>
                    <IsolatedText text={warning} />
                  </span>
                )}
              </li>
            );
          })}
        </ul>
      )}
      {customerPanel}
      <div className="flex flex-wrap items-start gap-3">
        <ReadAloudButton id={row.row_id} item={spoken} speech={speech} />
      </div>
      {actions}
    </article>
  );
}
