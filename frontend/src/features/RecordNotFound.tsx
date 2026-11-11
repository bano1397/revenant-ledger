import { Link } from "react-router-dom";
import { BUTTON_BASE, BUTTON_PRIMARY_SIZE, FOCUS_RING } from "../components/Button";
import { ErrorArt } from "../components/ErrorArt";
import { Icon, type IconName } from "../components/Icon";

export interface RecordNotFoundProps {
  /** Screen heading in the active Language (the screen's one `h1`). */
  title: string;
  /** What is missing, in the active Language. */
  body: string;
  /** Parent list route: `/` for Page Review, `/customers`, `/reminders` (Requirement 17.3). */
  to: string;
  /** Label of the button to `to`, in the active Language. */
  backLabel: string;
  /** Icon of that button; defaults to the back arrow. */
  backIcon?: IconName;
}

/**
 * Shown when a route parameter names a record the Backend reports missing
 * (`PAGE_NOT_FOUND`, `CUSTOMER_NOT_FOUND`, `REMINDER_NOT_FOUND`). Callers pass
 * their own translated texts, so each screen keeps its strings in its own
 * namespace.
 */
export function RecordNotFound({ title, body, to, backLabel, backIcon = "back" }: RecordNotFoundProps) {
  return (
    <section data-record-not-found="true" className="flex flex-col items-start gap-4">
      <ErrorArt kind="ghost" />
      <h1 className="text-2xl font-bold">{title}</h1>
      <p role="alert">{body}</p>
      <Link
        to={to}
        className={`${BUTTON_BASE} ${BUTTON_PRIMARY_SIZE} ${FOCUS_RING} bg-lantern-400 text-ink-900 hover:bg-lantern-300`}
      >
        <Icon name={backIcon} size={28} />
        <span>{backLabel}</span>
      </Link>
    </section>
  );
}
