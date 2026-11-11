import { useMemo, useState, type CSSProperties, type ReactNode } from "react";
import { rows as rowsApi } from "../../api/endpoints";
import type { PageRow } from "../../api/schemas";
import { BUTTON_BASE, BUTTON_PRIMARY_SIZE, Button, FOCUS_RING } from "../../components/Button";
import { ErrorScreen } from "../../components/ErrorScreen";
import { Icon } from "../../components/Icon";
import type { ErrorAction } from "../../i18n/errorActions";
import { confirmGate, FIELD_KEYS, lanternState, type FieldKey } from "../../lib/lantern";
import { useLanguage } from "../../state/LanguageProvider";
import { useOnline } from "../../state/OnlineProvider";
import { AckStep, ackedSet } from "./AckStep";
import { FieldEditor } from "./FieldEditor";
import { GlowAmount, LanternField } from "./LanternField";
import { FIELD_LABEL, PageCard } from "./PageCard";
import { useReview } from "./ReviewContext";
import type { RowActionKind } from "./rowState";

const isFieldKey = (f: string): f is FieldKey => (FIELD_KEYS as readonly string[]).includes(f);

/** Error kinds shown by the card's action area; edit errors sit in the editor, customer errors in the panel (8.3). */
const ACTION_ERROR_KINDS: ReadonlySet<RowActionKind> = new Set(["confirm", "reject", "restore"]);

export interface ReviewCardProps {
  row: PageRow;
  /** Customer-resolution panel (task 8.3), passed through to `PageCard`. */
  customerPanel?: ReactNode;
  /** Ink_Lift card fade (task 8.5), passed through to `PageCard`. */
  className?: string;
  style?: CSSProperties;
}

/**
 * A Page_Card with the Lantern_Glow, inline editors, "this is right", the
 * AckStep and the confirm / reject / restore buttons (Requirements 10.10 to
 * 10.20, 10.33, 10.34, 11, 3.17, 3.18). Every request is sent only after a tap.
 */
export function ReviewCard({ row, customerPanel, className, style }: ReviewCardProps) {
  const { t, formatNumber, formatRupees } = useLanguage();
  const { pageId, state, dispatch, runRowAction, isPending, acks, refreshPage } = useReview();
  const { canMutate } = useOnline();
  const rowId = row.row_id;
  const proposed = row.status === "proposed";
  const editors = state.editors.get(rowId) ?? [];
  const rowError = state.errors.get(rowId);
  const actionError = rowError !== undefined && ACTION_ERROR_KINDS.has(rowError.kind) ? rowError : undefined;
  const errorCode = actionError?.error.error_code;
  // The Backend refuses to confirm a duplicate: reject is the only action left (Requirement 3.18).
  const duplicateOnly = proposed && errorCode === "DUPLICATE_ENTRY";
  const incomplete = errorCode === "ROW_INCOMPLETE" ? (actionError?.error.missing_fields ?? []) : [];
  const busy = state.pending.has(rowId);
  const locked = !canMutate || busy;
  const gate = useMemo(() => confirmGate(row, ackedSet(acks, rowId)), [row, acks, rowId]);
  const [ackFields, setAckFields] = useState<readonly FieldKey[] | null>(null);
  const [focusField, setFocusField] = useState<FieldKey | undefined>(undefined);

  const openEditor = (field: FieldKey) => {
    setFocusField(field);
    dispatch({ type: "openEditor", rowId, field });
  };
  const closeAllEditors = () => {
    for (const field of editors) dispatch({ type: "closeEditor", rowId, field });
  };

  const afterStatusChange = () => {
    setAckFields(null);
    closeAllEditors();
    void refreshPage();
  };

  const confirm = async () => {
    const result = await runRowAction(rowId, "confirm", (signal) => rowsApi.confirmRow(pageId, rowId, { signal }), (r) => r);
    if (result.ok) {
      afterStatusChange();
    } else if ("error" in result && result.error.error_code === "ROW_INCOMPLETE") {
      // Open the editor of every named field; focus goes to the first (Requirements 3.17, 10.20).
      const fields = (result.error.missing_fields ?? []).filter(isFieldKey);
      setAckFields(null);
      setFocusField(fields[0]);
      for (const field of fields) dispatch({ type: "openEditor", rowId, field });
    }
  };

  const setStatus = async (kind: "reject" | "restore") => {
    const send = kind === "reject" ? rowsApi.rejectRow : rowsApi.restoreRow;
    const result = await runRowAction(rowId, kind, (signal) => send(pageId, rowId, { signal }), (r) => r);
    if (result.ok) afterStatusChange();
  };

  /** "check again": load this row again and show what the server has now. */
  const reloadRow = async () => {
    try {
      const fresh = await rowsApi.getRow(pageId, rowId);
      dispatch({ type: "loaded", rows: [fresh], replace: false });
      dispatch({ type: "clearError", rowId });
      void refreshPage();
    } catch {
      // The error stays on the card; the shopkeeper can press again.
    }
  };

  const onConfirmTap = () => {
    if (gate.badgeCount > 0) {
      setAckFields(gate.blocking);
      return;
    }
    void confirm();
  };

  const onErrorAction = (action: ErrorAction) => {
    if (action.kind === "reject_row") void setStatus("reject");
    else if (action.kind === "retry" && actionError !== undefined) {
      if (actionError.kind === "confirm") onConfirmTap();
      else if (actionError.kind === "reject" || actionError.kind === "restore") void setStatus(actionError.kind);
    } else void reloadRow();
  };

  const renderField = (field: FieldKey, value: ReactNode) => {
    const f = row.fields[field];
    const lantern = proposed
      ? lanternState(f, acks.isAcknowledged(rowId, field))
      : ({ level: "none", reason: null, canAcknowledge: false } as const);
    const label = t(FIELD_LABEL[field]);
    const shown =
      field === "amount_paisa" && lantern.level !== "none" && !f.unclear && typeof f.current === "number" ? (
        <GlowAmount text={formatRupees(f.current)} />
      ) : (
        value
      );
    const editorOpen = proposed && editors.includes(field);
    return (
      <>
        <LanternField state={lantern}>{shown}</LanternField>
        {lantern.level !== "none" && lantern.canAcknowledge && (
          <Button
            icon="success"
            label={t("review.thisIsRight")}
            aria-label={t("review.thisIsRightFor", { field: label })}
            data-ack-button={field}
            onClick={() => acks.acknowledge(rowId, field)}
          />
        )}
        {proposed && !duplicateOnly && !editorOpen && (
          <Button
            icon="edit"
            label={t("action.edit")}
            aria-label={t("review.editFor", { field: label })}
            data-edit-button={field}
            onClick={() => openEditor(field)}
          />
        )}
        {incomplete.includes(field) && !row.missing_fields.includes(field) && (
          <span
            data-missing="true"
            className="inline-flex items-center gap-1 rounded-full bg-lantern-400 px-2 text-sm font-semibold text-ink-900"
          >
            <Icon name="alert" size={16} />
            <span>{t("review.needsAnswer")}</span>
          </span>
        )}
        {editorOpen && <FieldEditor key={field} row={row} field={field} focusOnOpen={focusField === field} />}
      </>
    );
  };

  const confirmPending = isPending(rowId, "confirm");
  const actions = (
    <div className="flex flex-col gap-3" data-row-actions={row.status}>
      {proposed && !duplicateOnly && (
        <div className="flex flex-col gap-2">
          <div className="flex flex-wrap gap-3">
            <button
              type="button"
              data-confirm-button="true"
              aria-busy={confirmPending}
              disabled={locked}
              onClick={onConfirmTap}
              className={`${BUTTON_BASE} ${BUTTON_PRIMARY_SIZE} ${FOCUS_RING} bg-lantern-400 text-ink-900 hover:bg-lantern-300`}
            >
              <Icon name={confirmPending ? "loading" : "confirm"} size={28} />
              <span>{t("review.confirm")}</span>
              {gate.badgeCount > 0 && (
                <span
                  data-lantern-badge={gate.badgeCount}
                  className="inline-flex items-center gap-1 rounded-full bg-ink-900 px-2 py-0.5 text-base text-lantern-300"
                >
                  <Icon name="lantern" size={18} />
                  <span aria-hidden="true">{formatNumber(gate.badgeCount)}</span>
                  <span className="sr-only">{t("review.badge", { count: formatNumber(gate.badgeCount) })}</span>
                </span>
              )}
            </button>
            <Button
              variant="danger"
              icon={isPending(rowId, "reject") ? "loading" : "reject"}
              label={t("review.reject")}
              aria-busy={isPending(rowId, "reject")}
              disabled={locked}
              onClick={() => void setStatus("reject")}
            />
          </div>
          <p className="flex items-start gap-2 text-base text-paper-100" data-undo-note="true">
            <Icon name="info" size={20} className="mt-1" />
            <span>{t("review.undoNotAvailable")}</span>
          </p>
        </div>
      )}
      {row.status === "rejected" && (
        <div className="flex flex-wrap gap-3">
          <Button
            icon={isPending(rowId, "restore") ? "loading" : "restore"}
            label={t("review.restore")}
            aria-busy={isPending(rowId, "restore")}
            disabled={locked}
            onClick={() => void setStatus("restore")}
          />
        </div>
      )}
      {proposed && ackFields !== null && !duplicateOnly && (
        <AckStep
          row={row}
          fields={ackFields}
          acks={acks}
          onEdit={openEditor}
          onConfirm={() => void confirm()}
          onClose={() => setAckFields(null)}
          disabled={locked}
          busy={confirmPending}
        />
      )}
      {busy && (
        <p role="status" className="flex items-center gap-2 text-base text-paper-200" data-busy="true">
          <Icon name="loading" size={20} />
          <span>{t("review.busy")}</span>
        </p>
      )}
      {actionError !== undefined && (
        <ErrorScreen error={actionError.error} screen="review" onAction={onErrorAction} disabled={locked} />
      )}
    </div>
  );

  return (
    <PageCard
      row={row}
      renderField={renderField}
      customerPanel={customerPanel}
      actions={actions}
      className={className}
      style={style}
    />
  );
}
