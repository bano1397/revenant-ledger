import { useEffect, useReducer, useRef, useState, type FormEvent } from "react";
import { isAbortError } from "../../api/client";
import { customers as customersApi, rows as rowsApi } from "../../api/endpoints";
import { isApiError, networkError, type ApiError } from "../../api/errors";
import type { CustomerActionResponse, MatchCandidate, MatchResult, PageRow } from "../../api/schemas";
import { BUTTON_BASE, Button, FOCUS_RING } from "../../components/Button";
import { Field, INPUT_CLASS } from "../../components/Field";
import { Icon } from "../../components/Icon";
import { IsolatedText } from "../../components/IsolatedText";
import { renderErrorText } from "../../i18n/errorCatalog";
import { customerPanelReducer, initialCustomerPanelState } from "../../lib/customerPanelState";
import { buildCreateBody, buildLinkBody, type CustomerActionBody } from "../../lib/requestBuilders";
import { useLanguage } from "../../state/LanguageProvider";
import { useOnline } from "../../state/OnlineProvider";
import { useReview } from "./ReviewContext";

/** At least 48 x 48 px like every button (Requirement 10.22), but laid out as a two-line card. */
const CANDIDATE_CLASS = `flex min-h-12 min-w-12 w-full flex-col items-start gap-1 rounded-xl border-2 border-night-600 bg-night-900 px-4 py-2 text-start text-base font-semibold text-paper-50 hover:bg-night-700 disabled:cursor-not-allowed disabled:opacity-60 ${FOCUS_RING}`;

function toApiError(error: unknown): ApiError {
  return isApiError(error) ? error : networkError(error);
}

/** Inline catalog message in the active Language (Requirement 10.25). */
function PanelError({ error }: { error: ApiError }) {
  const { lang, urduDigits } = useLanguage();
  return (
    <p
      role="alert"
      data-customer-error={error.error_code}
      className="flex items-start gap-2 text-base font-semibold text-blood-300"
    >
      <Icon name="alert" size={20} className="mt-1" />
      <span>{renderErrorText(error.error_code, lang, error, { urduDigits })}</span>
    </p>
  );
}

interface CandidateListProps {
  candidates: readonly MatchCandidate[];
  disabled: boolean;
  onPick: (customerId: string) => void;
}

/** Candidate buttons: name, score and source; none is selected (Requirement 10.22). */
function CandidateList({ candidates, disabled, onPick }: CandidateListProps) {
  const { t, formatNumber } = useLanguage();
  return (
    <ul className="flex flex-col gap-2" data-candidates="true">
      {candidates.map((c) => (
        <li key={c.customer_id}>
          <button
            type="button"
            data-candidate={c.customer_id}
            disabled={disabled}
            onClick={() => onPick(c.customer_id)}
            className={CANDIDATE_CLASS}
          >
            <span className="flex items-center gap-2 text-lg">
              <Icon name="customers" size={20} />
              <IsolatedText text={c.customer_name} />
            </span>
            <span className="text-sm font-normal text-paper-200">
              {t("review.customer.score", { score: formatNumber(c.score) })}
              {" · "}
              {c.matched_via === "alias" ? (
                <>
                  {t("review.customer.viaAlias")} <IsolatedText text={c.matched_string} />
                </>
              ) : (
                t("review.customer.viaName")
              )}
            </span>
          </button>
        </li>
      ))}
    </ul>
  );
}

interface CreateNewProps {
  proposedName: string;
  disabled: boolean;
  onCreate: (name: string) => boolean;
}

/** "New customer" with a name input prefilled from `proposed_name` (Requirement 10.24). */
function CreateNew({ proposedName, disabled, onCreate }: CreateNewProps) {
  const { t } = useLanguage();
  const [name, setName] = useState(proposedName);
  const [invalid, setInvalid] = useState(false);
  useEffect(() => {
    setName(proposedName);
    setInvalid(false);
  }, [proposedName]);
  const empty = name.trim() === "";
  return (
    <div className="flex flex-col gap-2" data-create-new="true">
      <Field
        label={t("review.customer.newName")}
        error={invalid ? t("validation.customerName", { max: 100 }) : undefined}
        errorLabel={t("review.editor.errorLabel")}
      >
        {(control) => (
          <input
            {...control}
            type="text"
            className={INPUT_CLASS}
            value={name}
            disabled={disabled}
            onChange={(e) => {
              setName(e.currentTarget.value);
              setInvalid(false);
            }}
          />
        )}
      </Field>
      <button
        type="button"
        data-create-button="true"
        disabled={disabled || empty}
        onClick={() => setInvalid(!onCreate(name))}
        className={`${BUTTON_BASE} ${FOCUS_RING} border-2 border-night-600 bg-night-800 text-paper-50 hover:bg-night-700`}
      >
        <Icon name="add" size={24} />
        <span>{t("review.customer.create")}</span>
        {!empty && <IsolatedText text={name.trim()} />}
      </button>
    </div>
  );
}

interface MatchOptionsProps {
  match: MatchResult;
  disabled: boolean;
  onPick: (customerId: string) => void;
  onCreate: (name: string) => boolean;
}

function MatchOptions({ match, disabled, onPick, onCreate }: MatchOptionsProps) {
  const { t } = useLanguage();
  const suggestion = match.status === "none" ? match.suggestion : undefined;
  return (
    <>
      {match.candidates.length > 0 && (
        <>
          <p className="text-base text-paper-100">{t("review.customer.pick")}</p>
          <CandidateList candidates={match.candidates} disabled={disabled} onPick={onPick} />
        </>
      )}
      {suggestion != null && <CreateNew proposedName={suggestion.proposed_name} disabled={disabled} onCreate={onCreate} />}
      {match.candidates.length === 0 && suggestion == null && (
        <p className="text-base text-paper-100" data-no-match="true">
          {t("review.customer.noMatch")}
        </p>
      )}
    </>
  );
}

interface SearchProps {
  initial: string;
  disabled: boolean;
  onPick: (customerId: string) => void;
  onCreate: (name: string) => boolean;
}

/** Search by name with `GET /customer-matches?name=` (the "change" flow). */
function CustomerSearch({ initial, disabled, onPick, onCreate }: SearchProps) {
  const { t } = useLanguage();
  const [query, setQuery] = useState(initial);
  const [result, setResult] = useState<MatchResult | undefined>(undefined);
  const [error, setError] = useState<ApiError | undefined>(undefined);
  const [searching, setSearching] = useState(false);
  const ctrl = useRef<AbortController | null>(null);
  useEffect(() => () => ctrl.current?.abort(), []);
  const search = async (e: FormEvent) => {
    e.preventDefault();
    const name = query.trim();
    if (name === "") return;
    ctrl.current?.abort();
    const c = new AbortController();
    ctrl.current = c;
    setSearching(true);
    setError(undefined);
    try {
      const found = await customersApi.matchCustomerName(name, { signal: c.signal });
      if (!c.signal.aborted) setResult(found);
    } catch (err) {
      if (!c.signal.aborted && !isAbortError(err)) setError(toApiError(err));
    } finally {
      if (!c.signal.aborted) setSearching(false);
    }
  };
  return (
    <div className="flex flex-col gap-3" data-customer-search="true">
      <form className="flex flex-col gap-2" onSubmit={(e) => void search(e)}>
        <Field label={t("review.customer.searchLabel")}>
          {(control) => (
            <input
              {...control}
              type="search"
              className={INPUT_CLASS}
              value={query}
              onChange={(e) => setQuery(e.currentTarget.value)}
            />
          )}
        </Field>
        <Button
          type="submit"
          icon={searching ? "loading" : "search"}
          label={t("review.customer.search")}
          aria-busy={searching}
          disabled={searching || query.trim() === ""}
        />
      </form>
      {error !== undefined && <PanelError error={error} />}
      {result !== undefined && <MatchOptions match={result} disabled={disabled} onPick={onPick} onCreate={onCreate} />}
    </div>
  );
}

/**
 * Customer-resolution panel of one proposed Page_Row (Requirements 10.21 to
 * 10.25). Nothing is linked or created before a tap; "remember this
 * spelling" starts unchecked and is unchecked again after every request; a
 * failure keeps the panel open and the link unchanged.
 */
export function CustomerPanel({ row }: { row: PageRow }) {
  const { t } = useLanguage();
  const { pageId, runRowAction, isPending, refreshPage, state } = useReview();
  const { canMutate } = useOnline();
  const [panel, send] = useReducer(customerPanelReducer, initialCustomerPanelState);
  const [changing, setChanging] = useState(false);
  const rowId = row.row_id;
  const link = row.customer_link;
  const pending = panel.pending || isPending(rowId, "customer");
  const disabled = !canMutate || pending || state.pending.has(rowId);
  const rowError = state.errors.get(rowId);
  const error = rowError?.kind === "customer" ? rowError.error : undefined;
  const unresolved = link.link_status === "unresolved";

  const run = async (body: CustomerActionBody) => {
    send({ type: "request_started" });
    const result = await runRowAction(
      rowId,
      "customer",
      (signal) => rowsApi.customerAction(pageId, rowId, body, { signal }),
      (r: CustomerActionResponse) => r.row,
    );
    send({ type: "request_finished" });
    if (result.ok) {
      setChanging(false);
      void refreshPage();
    }
  };
  const onPick = (customerId: string) => void run(buildLinkBody(customerId, panel.saveAlias));
  const onCreate = (name: string): boolean => {
    const body = buildCreateBody(name, panel.saveAlias);
    if ("error" in body) return false;
    void run(body);
    return true;
  };

  const open = unresolved || changing;
  return (
    <section
      data-customer-panel={unresolved ? "unresolved" : "linked"}
      aria-label={t("review.customer.title")}
      className="flex flex-col gap-3 rounded-xl border-2 border-night-600 bg-night-900 p-3"
    >
      {unresolved ? (
        <p className="flex items-start gap-2 font-semibold text-lantern-200">
          <Icon name="customers" size={20} className="mt-1" />
          <span>{t("review.customer.unresolved")}</span>
        </p>
      ) : (
        <div className="flex flex-wrap items-center justify-between gap-2" data-customer-linked={link.customer_id ?? ""}>
          <p className="flex flex-wrap items-center gap-2">
            <Icon name="success" size={20} />
            <span>{t("review.customer.linkedTo")}</span>
            <IsolatedText className="font-semibold" text={link.customer_name ?? t("common.notAvailable")} />
            <span className="text-sm text-paper-200">
              {t(link.link_status === "auto_exact" ? "review.customer.byReader" : "review.customer.byYou")}
            </span>
          </p>
          {!changing && (
            <Button
              icon="edit"
              label={t("review.customer.change")}
              disabled={!canMutate}
              onClick={() => setChanging(true)}
            />
          )}
        </div>
      )}
      {open && (
        <>
          {unresolved && row.match !== null ? (
            <MatchOptions match={row.match} disabled={disabled} onPick={onPick} onCreate={onCreate} />
          ) : (
            <CustomerSearch
              initial={row.fields.customer.unclear ? "" : (row.fields.customer.current ?? "")}
              disabled={disabled}
              onPick={onPick}
              onCreate={onCreate}
            />
          )}
          <label className="flex min-h-12 cursor-pointer items-center gap-3 text-base">
            <input
              type="checkbox"
              data-save-alias="true"
              className={`size-6 shrink-0 accent-lantern-400 ${FOCUS_RING}`}
              checked={panel.saveAlias}
              disabled={pending}
              onChange={(e) => send({ type: "set_save_alias", value: e.currentTarget.checked })}
            />
            <span>{t("review.customer.rememberSpelling")}</span>
          </label>
          {changing && (
            <Button icon="reject" label={t("review.customer.cancelChange")} disabled={pending} onClick={() => setChanging(false)} />
          )}
        </>
      )}
      {pending && (
        <p role="status" className="flex items-center gap-2 text-base text-paper-200">
          <Icon name="loading" size={20} />
          <span>{t("review.busy")}</span>
        </p>
      )}
      {error !== undefined && <PanelError error={error} />}
    </section>
  );
}
