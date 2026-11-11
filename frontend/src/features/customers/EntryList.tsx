import { ArrowDownToLine, ArrowUpFromLine } from "lucide-react";
import { useState } from "react";
import { listEntries } from "../../api/endpoints/entries";
import { SHOW_MORE_STEP, windowItems } from "../../api/paging";
import type { Entry, EntryType } from "../../api/schemas";
import { Button } from "../../components/Button";
import { ErrorScreen } from "../../components/ErrorScreen";
import { IsolatedText } from "../../components/IsolatedText";
import { RupeeText } from "../../components/RupeeText";
import { Skeleton } from "../../components/Skeleton";
import { useLanguage } from "../../state/LanguageProvider";
import { useRequest } from "../../state/useRequest";
import { asApiError } from "./errors";
import { EntryHistory } from "./HistoryView";

/** Entry type with its icon and label: up = credit given, down = payment received. */
function TypeLabel({ type }: { type: EntryType }) {
  const { t } = useLanguage();
  const Glyph = type === "udhaar" ? ArrowUpFromLine : ArrowDownToLine;
  return (
    <span className="inline-flex items-center gap-2" data-entry-type={type}>
      <Glyph aria-hidden="true" focusable="false" size={20} className="pointer-events-none shrink-0" />
      <span>{t(type === "udhaar" ? "entryType.udhaar" : "entryType.jama")}</span>
    </span>
  );
}

function EntryItem({ entry }: { entry: Entry }) {
  const { t, formatDate } = useLanguage();
  const [open, setOpen] = useState(false);
  return (
    <li data-entry-id={entry.id} className="flex flex-col gap-2 rounded-lg border-2 border-night-600 p-3">
      <div className="flex flex-wrap items-center justify-between gap-x-4 gap-y-1">
        <span>{formatDate(entry.entry_date)}</span>
        <TypeLabel type={entry.entry_type} />
        <span className="text-lg font-semibold">
          <RupeeText paisa={entry.amount_paisa} />
        </span>
      </div>
      {entry.notes !== null && entry.notes !== "" && <IsolatedText text={entry.notes} className="text-paper-200" />}
      <Button
        icon="clock"
        label={t(open ? "customers.entryHistoryHide" : "customers.entryHistoryShow")}
        aria-expanded={open}
        onClick={() => setOpen((o) => !o)}
      />
      {open && <EntryHistory entryId={entry.id} />}
    </li>
  );
}

/**
 * Confirmed entries of one customer from `GET /entries` (Requirement 12.7):
 * a bare array shown in the Backend order with a "show more" window (F1, F11).
 */
export function EntryList({ customerId }: { customerId: string }) {
  const { t } = useLanguage();
  const [shown, setShown] = useState(SHOW_MORE_STEP);
  const req = useRequest(
    (signal) => listEntries({ customerId, status: "confirmed" }, { signal }),
    [customerId],
  );
  const view = req.data === undefined ? undefined : windowItems(req.data, shown);
  return (
    <section className="flex flex-col gap-3 rounded-2xl bg-night-800 p-4 text-paper-50">
      <h2 className="text-lg font-semibold">{t("customers.entriesTitle")}</h2>
      {req.status === "error" ? (
        <ErrorScreen error={asApiError(req.error)} screen="customer" onAction={() => req.retry()} />
      ) : view === undefined ? (
        <Skeleton label={t("customers.entriesLoading")} lines={3} />
      ) : view.visible.length === 0 ? (
        <p className="text-base text-paper-200">{t("customers.entriesEmpty")}</p>
      ) : (
        <>
          <ul aria-label={t("customers.entriesTitle")} className="flex flex-col gap-2">
            {view.visible.map((e) => (
              <EntryItem key={e.id} entry={e} />
            ))}
          </ul>
          {view.hasMore && (
            <Button icon="next" label={t("action.showMore")} onClick={() => setShown(view.next)} />
          )}
        </>
      )}
    </section>
  );
}
