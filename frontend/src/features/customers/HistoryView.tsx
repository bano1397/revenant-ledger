import { getCustomerAudit, getEntryAudit } from "../../api/endpoints/audit";
import type { AuditRecord } from "../../api/schemas";
import { ErrorScreen } from "../../components/ErrorScreen";
import { Icon } from "../../components/Icon";
import { IsolatedText } from "../../components/IsolatedText";
import { Skeleton } from "../../components/Skeleton";
import type { MessageKey } from "../../i18n";
import { localiseDigits } from "../../lib/digits";
import { useLanguage } from "../../state/LanguageProvider";
import { useRequest, type RequestState } from "../../state/useRequest";
import { asApiError } from "./errors";

const ACTION_KEYS: Readonly<Record<string, MessageKey>> = {
  "customer.create": "customers.audit.action.customer.create",
  "customer.update": "customers.audit.action.customer.update",
  "customer.delete": "customers.audit.action.customer.delete",
  "customer.merge_target": "customers.audit.action.customer.merge_target",
  "alias.create": "customers.audit.action.alias.create",
  "alias.delete": "customers.audit.action.alias.delete",
  "alias.reassign": "customers.audit.action.alias.reassign",
  "entry.create": "customers.audit.action.entry.create",
  "entry.create_confirmed": "customers.audit.action.entry.create_confirmed",
  "entry.confirm": "customers.audit.action.entry.confirm",
  "entry.unconfirm": "customers.audit.action.entry.unconfirm",
  "entry.update": "customers.audit.action.entry.update",
  "entry.delete": "customers.audit.action.entry.delete",
  "entry.reassign": "customers.audit.action.entry.reassign",
};

const ACTOR_KEYS: Readonly<Record<string, MessageKey>> = {
  shopkeeper: "customers.audit.actor.shopkeeper",
  system: "customers.audit.actor.system",
};

const pad = (n: number) => String(n).padStart(2, "0");

/** Splits a Backend timestamp into the device's local ISO date and `HH:MM`; `undefined` if unreadable. */
export function localDateTime(timestamp: string): { date: string; time: string } | undefined {
  const d = new Date(timestamp);
  if (Number.isNaN(d.getTime())) return undefined;
  return {
    date: `${String(d.getFullYear()).padStart(4, "0")}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`,
    time: `${pad(d.getHours())}:${pad(d.getMinutes())}`,
  };
}

/** One audit record, read-only: action, actor and time (Requirement 12.8). */
function AuditItem({ record }: { record: AuditRecord }) {
  const { t, lang, urduDigits, formatDate } = useLanguage();
  const actionKey = ACTION_KEYS[record.action_type];
  const actorKey = ACTOR_KEYS[record.actor];
  const when = localDateTime(record.timestamp);
  return (
    <li data-audit-id={record.id} className="rounded-lg border-2 border-night-600 p-3">
      <dl className="grid grid-cols-1 gap-1 sm:grid-cols-3">
        <div className="flex flex-col">
          <dt className="text-sm text-paper-200">{t("customers.audit.actionLabel")}</dt>
          <dd>{actionKey !== undefined ? t(actionKey) : <IsolatedText text={record.action_type} />}</dd>
        </div>
        <div className="flex flex-col">
          <dt className="text-sm text-paper-200">{t("customers.audit.actorLabel")}</dt>
          <dd>{actorKey !== undefined ? t(actorKey) : <IsolatedText text={record.actor} />}</dd>
        </div>
        <div className="flex flex-col">
          <dt className="text-sm text-paper-200">{t("customers.audit.timeLabel")}</dt>
          <dd>
            {when === undefined ? (
              <IsolatedText text={record.timestamp} />
            ) : (
              <time dateTime={record.timestamp}>
                {t("customers.audit.at", {
                  date: formatDate(when.date),
                  time: localiseDigits(when.time, lang, { urduDigits }),
                })}
              </time>
            )}
          </dd>
        </div>
      </dl>
    </li>
  );
}

/** Audit records as the Backend returned them, with loading, empty and error states. No control changes them. */
function AuditList({ req, label }: { req: RequestState<AuditRecord[]>; label: string }) {
  const { t } = useLanguage();
  if (req.status === "error") {
    return <ErrorScreen error={asApiError(req.error)} screen="customer" onAction={() => req.retry()} />;
  }
  if (req.data === undefined) return <Skeleton label={t("customers.historyLoading")} lines={3} />;
  if (req.data.length === 0) return <p className="text-base text-paper-200">{t("customers.historyEmpty")}</p>;
  return (
    <ul aria-label={label} data-read-only="true" className="flex flex-col gap-2">
      {req.data.map((r) => (
        <AuditItem key={r.id} record={r} />
      ))}
    </ul>
  );
}

/** `GET /customers/{id}/audit`, read-only (Requirement 12.8). */
export function CustomerHistory({ customerId }: { customerId: string }) {
  const { t } = useLanguage();
  const req = useRequest((signal) => getCustomerAudit(customerId, { signal }), [customerId]);
  return (
    <div className="flex flex-col gap-2">
      <p className="flex items-center gap-2 text-sm text-paper-200">
        <Icon name="lock" size={20} />
        <span>{t("customers.historyReadOnly")}</span>
      </p>
      <AuditList req={req} label={t("customers.historyListLabel")} />
    </div>
  );
}

/** `GET /entries/{id}/audit` for one selected entry, read-only (Requirement 12.8). */
export function EntryHistory({ entryId }: { entryId: string }) {
  const { t } = useLanguage();
  const req = useRequest((signal) => getEntryAudit(entryId, { signal }), [entryId]);
  return <AuditList req={req} label={t("customers.entryHistoryListLabel")} />;
}
