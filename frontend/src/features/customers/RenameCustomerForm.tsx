import { useMemo, useRef, useState, type FormEvent } from "react";
import { renameCustomer } from "../../api/endpoints/customers";
import type { ApiError } from "../../api/errors";
import type { Customer } from "../../api/schemas";
import { Button } from "../../components/Button";
import { ErrorScreen } from "../../components/ErrorScreen";
import { Field, INPUT_CLASS } from "../../components/Field";
import { Icon } from "../../components/Icon";
import { singleFlight } from "../../lib/singleFlight";
import { validateCustomerName, type ValidationMessage } from "../../lib/validators";
import { useLanguage } from "../../state/LanguageProvider";
import { useOnline } from "../../state/OnlineProvider";
import { asApiError } from "./errors";

export interface RenameCustomerFormProps {
  customerId: string;
  /** Called with the Backend answer after `PATCH /customers/{id}` succeeds. */
  onRenamed: (customer: Customer) => void;
}

/**
 * Rename (Requirements 12.15, 12.17): the trimmed name must have 1 to 100
 * characters or no request is sent. Success clears the input and the screen
 * shows the new name; failure keeps the typed text and the previous name.
 */
export function RenameCustomerForm({ customerId, onRenamed }: RenameCustomerFormProps) {
  const { t } = useLanguage();
  const { canMutate } = useOnline();
  const [name, setName] = useState("");
  const [invalid, setInvalid] = useState<ValidationMessage | null>(null);
  const [error, setError] = useState<ApiError | null>(null);
  const [renamed, setRenamed] = useState<string | null>(null);
  const [pending, setPending] = useState(false);
  const onRenamedRef = useRef(onRenamed);
  onRenamedRef.current = onRenamed;

  const send = useMemo(
    () =>
      singleFlight(async (trimmed: string) => {
        setPending(true);
        setError(null);
        setRenamed(null);
        try {
          const customer = await renameCustomer(customerId, trimmed);
          setName("");
          setRenamed(customer.name);
          onRenamedRef.current(customer);
        } catch (err) {
          setError(asApiError(err));
        } finally {
          setPending(false);
        }
      }),
    [customerId],
  );

  const submit = () => {
    const check = validateCustomerName(name);
    if (!check.ok) {
      setInvalid(check.message);
      setRenamed(null);
      return;
    }
    setInvalid(null);
    void send(check.value);
  };

  const onSubmit = (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    submit();
  };

  return (
    <section className="flex flex-col gap-3 rounded-2xl bg-night-800 p-4 text-paper-50">
      <h2 className="text-lg font-semibold">{t("customers.renameTitle")}</h2>
      <form noValidate onSubmit={onSubmit} className="flex flex-col gap-3">
        <Field
          label={t("customers.renameLabel")}
          error={invalid === null ? undefined : t(invalid.key, invalid.params)}
          errorLabel={t("components.errorLabel")}
        >
          {(control) => (
            <input
              {...control}
              type="text"
              autoComplete="off"
              className={INPUT_CLASS}
              value={name}
              onChange={(e) => setName(e.target.value)}
            />
          )}
        </Field>
        <Button
          type="submit"
          icon={pending ? "loading" : "edit"}
          label={t("customers.renameButton")}
          disabled={!canMutate || pending}
          aria-busy={pending}
        />
      </form>
      {renamed !== null && (
        <p role="status" className="flex items-center gap-2 text-base">
          <Icon name="success" size={20} />
          <span dir="auto" style={{ unicodeBidi: "isolate" }}>
            {t("customers.renamed", { name: renamed })}
          </span>
        </p>
      )}
      {error !== null && (
        <ErrorScreen error={error} screen="customer" disabled={!canMutate || pending} onAction={submit} />
      )}
    </section>
  );
}
