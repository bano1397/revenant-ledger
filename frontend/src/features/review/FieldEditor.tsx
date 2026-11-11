import { ArrowDownToLine, ArrowUpFromLine } from "lucide-react";
import { useEffect, useId, useRef, useState, type FormEvent } from "react";
import { rows as rowsApi } from "../../api/endpoints";
import type { ApiError } from "../../api/errors";
import type { EntryType, PageRow, RowEditResponse } from "../../api/schemas";
import { BUTTON_BASE, Button, FOCUS_RING } from "../../components/Button";
import { Field, INPUT_CLASS } from "../../components/Field";
import { Icon } from "../../components/Icon";
import { renderErrorText } from "../../i18n/errorCatalog";
import type { FieldKey } from "../../lib/lantern";
import { rupeeDigits } from "../../lib/money";
import { buildRowPatch, rowPatchFromInput, type RowPatch } from "../../lib/requestBuilders";
import type { ValidationMessage } from "../../lib/validationMessage";
import { useLanguage } from "../../state/LanguageProvider";
import { useNotices } from "../../state/NoticeProvider";
import { useOnline } from "../../state/OnlineProvider";
import { FIELD_LABEL } from "./PageCard";
import { useReview } from "./ReviewContext";

/**
 * Text the editor starts with: the Backend value as typed digits or text.
 * An unclear or empty field starts empty, so no guessed value is offered
 * (Requirement 10.32).
 */
export function initialEditorText(row: PageRow, field: Exclude<FieldKey, "type">): string {
  const f = row.fields[field];
  if (f.unclear || f.current === null) return "";
  if (field === "amount_paisa") return typeof f.current === "number" ? rupeeDigits(f.current) : "";
  return String(f.current);
}

/** The PATCH response without its notices: the row that replaces the card data. */
export function rowOfEdit(response: RowEditResponse): PageRow {
  const { notices: _notices, ...row } = response;
  return row;
}

type EditorError = { kind: "validation"; message: ValidationMessage } | { kind: "api"; error: ApiError };

export interface FieldEditorProps {
  row: PageRow;
  field: FieldKey;
  /** Move focus into the editor when it opens (the pencil, the AckStep, or the first `ROW_INCOMPLETE` field). */
  focusOnOpen?: boolean;
}

const HINT: Partial<Record<FieldKey, "review.editor.amountHint" | "review.editor.dateHint">> = {
  amount_paisa: "review.editor.amountHint",
  date: "review.editor.dateHint",
};

/**
 * Inline editor of one field (Requirements 10.10 to 10.14, 11.7, 11.8). The
 * amount goes through `parseAmountInput`, the date and text pass unchanged,
 * and the type is a two-button choice. Saving sends a PATCH with only this
 * field. A failure keeps the editor open with the typed text and the stored
 * row unchanged; a success replaces the row, shows any notices and counts
 * the field as acknowledged.
 */
export function FieldEditor({ row, field, focusOnOpen = false }: FieldEditorProps) {
  const { lang, urduDigits, t } = useLanguage();
  const { pageId, dispatch, runRowAction, isPending, acks } = useReview();
  const { push } = useNotices();
  const { canMutate } = useOnline();
  const rowId = row.row_id;
  const isType = field === "type";
  const [initialText] = useState(() => (field === "type" ? "" : initialEditorText(row, field)));
  const [text, setText] = useState(initialText);
  const [initialChoice] = useState<EntryType | undefined>(() =>
    !row.fields.type.unclear && row.fields.type.current !== null ? row.fields.type.current : undefined,
  );
  const [choice, setChoice] = useState<EntryType | undefined>(initialChoice);
  const [error, setError] = useState<EditorError | undefined>(undefined);
  const pending = isPending(rowId, "patch");
  const label = t(FIELD_LABEL[field]);
  const inputRef = useRef<HTMLInputElement | null>(null);
  const firstChoiceRef = useRef<HTMLButtonElement | null>(null);
  const groupId = useId();

  // Focus once, when the editor opens.
  const focusOnMount = useRef(focusOnOpen);
  useEffect(() => {
    if (focusOnMount.current) (isType ? firstChoiceRef.current : inputRef.current)?.focus();
  }, [isType]);

  const markDirty = (dirty: boolean) => dispatch({ type: "setDirty", rowId, field, dirty });

  const save = async () => {
    let patch: RowPatch;
    if (field === "type") {
      if (choice === undefined) return;
      patch = buildRowPatch("type", choice);
    } else {
      const parsed = rowPatchFromInput(field, text);
      if (!parsed.ok) {
        setError({ kind: "validation", message: parsed.message });
        return;
      }
      patch = parsed.patch;
    }
    setError(undefined);
    const result = await runRowAction(
      rowId,
      "patch",
      (signal) => rowsApi.patchRow(pageId, rowId, patch, { signal }),
      rowOfEdit,
    );
    if (result.ok) {
      for (const notice of result.value.notices) push(notice);
      acks.acknowledge(rowId, field);
      dispatch({ type: "closeEditor", rowId, field });
    } else if ("error" in result) {
      setError({ kind: "api", error: result.error });
    }
  };

  const onSubmit = (event: FormEvent) => {
    event.preventDefault();
    void save();
  };

  const errorText =
    error === undefined
      ? undefined
      : `${t("review.editor.notSaved")} ${
          error.kind === "validation"
            ? t(error.message.key, error.message.params)
            : renderErrorText(error.error.error_code, lang, error.error, { urduDigits })
        }`;

  return (
    <form
      onSubmit={onSubmit}
      data-editor={field}
      className="flex w-full basis-full flex-col gap-3 rounded-xl border-2 border-night-600 bg-night-900 p-3"
      noValidate
    >
      {isType ? (
        <div className="flex flex-col gap-2">
          <p id={groupId} className="text-base font-semibold">
            {t("review.editor.chooseType")}
          </p>
          <div role="group" aria-labelledby={groupId} className="flex flex-wrap gap-3">
            {(["udhaar", "jama"] as const).map((type, i) => {
              const Glyph = type === "udhaar" ? ArrowUpFromLine : ArrowDownToLine;
              const on = choice === type;
              return (
                <button
                  key={type}
                  ref={i === 0 ? firstChoiceRef : undefined}
                  type="button"
                  aria-pressed={on}
                  data-choice={type}
                  onClick={() => {
                    setChoice(type);
                    markDirty(type !== initialChoice);
                  }}
                  className={`${BUTTON_BASE} ${FOCUS_RING} border-2 ${
                    on ? "border-lantern-300 bg-lantern-400 text-ink-900" : "border-night-600 bg-night-800 text-paper-50"
                  }`}
                >
                  <Glyph aria-hidden="true" focusable="false" size={22} className="pointer-events-none shrink-0" />
                  <span>{t(type === "udhaar" ? "entryType.udhaar" : "entryType.jama")}</span>
                </button>
              );
            })}
          </div>
          {errorText !== undefined && (
            <p className="flex items-start gap-2 text-base font-semibold text-blood-300">
              <Icon name="alert" size={20} className="mt-1" />
              <span>{errorText}</span>
            </p>
          )}
        </div>
      ) : (
        <Field
          label={label}
          hint={HINT[field] !== undefined ? t(HINT[field]) : undefined}
          error={errorText}
          errorLabel={t("review.editor.errorLabel")}
        >
          {(control) => (
            <input
              {...control}
              ref={inputRef}
              type="text"
              inputMode={field === "amount_paisa" ? "decimal" : "text"}
              autoComplete="off"
              value={text}
              onChange={(e) => {
                setText(e.target.value);
                markDirty(e.target.value !== initialText);
              }}
              className={INPUT_CLASS}
            />
          )}
        </Field>
      )}
      <div className="flex flex-wrap gap-3">
        <Button
          type="submit"
          icon={pending ? "loading" : "confirm"}
          label={t("action.save")}
          aria-label={t("review.editor.saveFor", { field: label })}
          aria-busy={pending}
          disabled={!canMutate || pending || (isType && choice === undefined)}
        />
        <Button
          icon="stop"
          label={t("action.cancel")}
          aria-label={t("review.editor.cancelFor", { field: label })}
          disabled={pending}
          onClick={() => dispatch({ type: "closeEditor", rowId, field })}
        />
      </div>
    </form>
  );
}
