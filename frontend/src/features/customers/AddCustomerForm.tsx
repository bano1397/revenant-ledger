import { useMemo, useRef, useState, type FormEvent } from "react";
import { createCustomer } from "../../api/endpoints/customers";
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

export interface AddCustomerFormProps {
  /** Called after `POST /customers` succeeds, so the screen reloads the balances. */
  onAdded: (customer: Customer) => void;
}

/**
 * "Add customer" (Requirements 12.6, 12.17): the trimmed name must have 1 to
 * 100 characters or no request is sent. Success shows the new name and
 * clears the input; failure keeps the typed text and shows the Error_Screen.
 */
export function AddCustomerForm({ onAdded }: AddCustomerFormProps) {
  const { t } = useLanguage();
  const { canMutate } = useOnline();
  const [name, setName] = useState("");
  const [invalid, setInvalid] = useState<ValidationMessage | null>(null);
  const [error, setError] = useState<ApiError | null>(null);
  const [added, setAdded] = useState<string | null>(null);
  const [pending, setPending] = useState(false);
  const onAddedRef = useRef(onAdded);
  onAddedRef.current = onAdded;

  const send = useMemo(
    () =>
      singleFlight(async (trimmed: string) => {
        setPending(true);
        setError(null);
        setAdded(null);
        try {
          const customer = await createCustomer(trimmed);
          setName("");
          setAdded(customer.name);
          onAddedRef.current(customer);
        } catch (err) {
          setError(asApiError(err));
        } finally {
          setPending(false);
        }
      }),
    [],
  );

  const submit = () => {
    const check = validateCustomerName(name);
    if (!check.ok) {
      setInvalid(check.message);
      setAdded(null);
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
      <h2 className="text-lg font-semibold">{t("customers.addTitle")}</h2>
      <form noValidate onSubmit={onSubmit} className="flex flex-col gap-3">
        <Field
          label={t("customers.addLabel")}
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
          icon={pending ? "loading" : "add"}
          label={t("customers.addButton")}
          disabled={!canMutate || pending}
          aria-busy={pending}
        />
      </form>
      {added !== null && (
        <p role="status" className="flex items-center gap-2 text-base">
          <Icon name="success" size={20} />
          <span dir="auto" style={{ unicodeBidi: "isolate" }}>
            {t("customers.added", { name: added })}
          </span>
        </p>
      )}
      {error !== null && (
        <ErrorScreen error={error} screen="customers" disabled={!canMutate || pending} onAction={submit} />
      )}
    </section>
  );
}
