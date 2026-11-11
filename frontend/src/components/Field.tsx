import { useId, type ReactNode } from "react";
import { FOCUS_RING } from "./Button";
import { Icon } from "./Icon";

/** Props a Field passes to its control so label, hint and error are wired up. */
export interface FieldControlProps {
  id: string;
  "aria-invalid": boolean;
  "aria-describedby": string | undefined;
  dir: "auto";
}

/** Input styling shared by every form control: 48 px target and the focus ring. */
export const INPUT_CLASS = `block w-full min-h-12 rounded-lg border-2 border-night-600 bg-night-900 px-3 text-base text-paper-50 aria-[invalid=true]:border-blood-300 ${FOCUS_RING}`;

export interface FieldProps {
  /** Visible label in the active Language (Requirement 5.8). Required. */
  label: string;
  /** Inline error text in the active Language; shown with an icon (Requirement 5.9). */
  error?: string;
  /** Accessible prefix read before the error text, for example "Error". */
  errorLabel?: string;
  hint?: string;
  /** Renders the control. The Field never touches its value, so typed text is kept. */
  children: (control: FieldControlProps) => ReactNode;
}

export function Field({ label, error, errorLabel, hint, children }: FieldProps) {
  const id = useId();
  const hintId = `${id}-hint`;
  const errorId = `${id}-error`;
  const hasError = error !== undefined && error !== "";
  const describedBy = [hint !== undefined ? hintId : "", hasError ? errorId : ""]
    .filter((s) => s !== "")
    .join(" ");

  return (
    <div className="flex flex-col gap-1">
      <label htmlFor={id} className="text-base font-semibold text-paper-50">
        {label}
      </label>
      {hint !== undefined && (
        <p id={hintId} className="text-sm text-paper-200">
          {hint}
        </p>
      )}
      {children({
        id,
        "aria-invalid": hasError,
        "aria-describedby": describedBy === "" ? undefined : describedBy,
        dir: "auto",
      })}
      {hasError && (
        <p id={errorId} className="flex items-start gap-2 text-base font-semibold text-blood-300">
          <Icon name="alert" size={20} className="mt-1" />
          <span>
            {errorLabel !== undefined && <span className="sr-only">{`${errorLabel}:`}</span>}
            {errorLabel !== undefined && " "}
            {error}
          </span>
        </p>
      )}
    </div>
  );
}
