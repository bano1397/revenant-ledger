import { Field, INPUT_CLASS } from "../../components/Field";
import { useLanguage } from "../../state/LanguageProvider";

export interface CustomerSearchProps {
  value: string;
  onChange: (value: string) => void;
}

/** Search box over the loaded cards. The text never leaves the device (Requirement 12.5). */
export function CustomerSearch({ value, onChange }: CustomerSearchProps) {
  const { t } = useLanguage();
  return (
    <div role="search">
      <Field label={t("customers.searchLabel")} hint={t("customers.searchHint")}>
        {(control) => (
          <input
            {...control}
            type="search"
            autoComplete="off"
            className={INPUT_CLASS}
            value={value}
            onChange={(e) => onChange(e.target.value)}
          />
        )}
      </Field>
    </div>
  );
}
