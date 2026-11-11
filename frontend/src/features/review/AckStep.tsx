import { useEffect, useRef } from "react";
import type { PageRow } from "../../api/schemas";
import { Button } from "../../components/Button";
import { Icon } from "../../components/Icon";
import { confirmGate, FIELD_KEYS, lanternState, type FieldKey } from "../../lib/lantern";
import type { AckStore } from "../../state/useAckStore";
import { ackKey } from "../../state/useAckStore";
import { useLanguage } from "../../state/LanguageProvider";
import { FIELD_LABEL } from "./PageCard";

/** The row's Acknowledged_Fields as the key set `confirmGate` reads. */
export function ackedSet(acks: AckStore, rowId: string): ReadonlySet<string> {
  return new Set(FIELD_KEYS.filter((f) => acks.isAcknowledged(rowId, f)).map((f) => ackKey(rowId, f)));
}

export interface AckStepProps {
  row: PageRow;
  /** The blocking fields when the step opened; each stays listed and shows "checked" once handled. */
  fields: readonly FieldKey[];
  acks: AckStore;
  /** Opens the editor of an unclear field (it cannot be acknowledged, Requirement 10.20). */
  onEdit: (field: FieldKey) => void;
  /** Sends the confirm request; only callable once no field blocks. */
  onConfirm: () => void;
  onClose: () => void;
  /** Disables the confirm button, for example while offline or while a request of this card runs. */
  disabled: boolean;
  busy: boolean;
}

/**
 * Confirmation step for a card with glowing fields (Requirement 11.9). Each
 * `low` field gets "this is right"; an unclear field only gets "edit". The
 * confirm button of the step stays disabled, and no confirm request is sent,
 * until no listed field blocks any more.
 */
export function AckStep({ row, fields, acks, onEdit, onConfirm, onClose, disabled, busy }: AckStepProps) {
  const { t, formatNumber } = useLanguage();
  const headingRef = useRef<HTMLHeadingElement | null>(null);
  const headingId = `ack-${row.row_id}-title`;
  const remaining = confirmGate(row, ackedSet(acks, row.row_id)).badgeCount;

  useEffect(() => {
    headingRef.current?.focus();
  }, []);

  return (
    <section
      aria-labelledby={headingId}
      data-ack-step={row.row_id}
      className="flex flex-col gap-3 rounded-xl border-2 border-lantern-500 bg-night-900 p-4"
    >
      <h3 id={headingId} ref={headingRef} tabIndex={-1} className="flex items-center gap-2 text-lg font-bold">
        <Icon name="lantern" size={24} />
        <span>{t("review.ack.title")}</span>
      </h3>
      <p className="text-base text-paper-100">{t("review.ack.body")}</p>
      <ul className="flex flex-col gap-3">
        {fields.map((field) => {
          const state = lanternState(row.fields[field], acks.isAcknowledged(row.row_id, field));
          const label = t(FIELD_LABEL[field]);
          return (
            <li key={field} data-ack-field={field} data-ack-done={state.level !== "glow"} className="flex flex-wrap items-center gap-3">
              <span className="min-w-24 font-semibold">{label}</span>
              {state.level !== "glow" ? (
                <span className="inline-flex items-center gap-2 text-emerald-200">
                  <Icon name="success" size={20} />
                  <span>{t("review.ack.checked")}</span>
                </span>
              ) : state.canAcknowledge ? (
                <Button
                  icon="success"
                  label={t("review.thisIsRight")}
                  aria-label={t("review.thisIsRightFor", { field: label })}
                  onClick={() => acks.acknowledge(row.row_id, field)}
                />
              ) : (
                <>
                  <span className="inline-flex items-center gap-2 text-lantern-300">
                    <Icon name="lantern" size={20} />
                    <span>{t("review.ack.unclearHint")}</span>
                  </span>
                  <Button
                    icon="edit"
                    label={t("action.edit")}
                    aria-label={t("review.editFor", { field: label })}
                    onClick={() => onEdit(field)}
                  />
                </>
              )}
            </li>
          );
        })}
      </ul>
      {remaining > 0 && (
        <p className="text-base text-lantern-200" data-ack-remaining={remaining}>
          {t("review.ack.remaining", { count: formatNumber(remaining) })}
        </p>
      )}
      <p className="flex items-start gap-2 text-base text-paper-100" data-undo-note="true">
        <Icon name="info" size={20} className="mt-1" />
        <span>{t("review.undoNotAvailable")}</span>
      </p>
      <div className="flex flex-wrap gap-3">
        <Button
          variant="primary"
          icon={busy ? "loading" : "confirm"}
          label={t("review.confirm")}
          aria-busy={busy}
          data-ack-confirm="true"
          disabled={disabled || remaining > 0}
          onClick={onConfirm}
        />
        <Button icon="back" label={t("review.ack.close")} onClick={onClose} />
      </div>
    </section>
  );
}
