/** Strings used by the shared components in `src/components/`. */
export const en = {
  "components.loading": "Loading",
  "components.errorLabel": "Error",
  "components.advance": "Advance",
  "components.advanceHint": "paid in advance by the customer",
} as const;

export const ur: Record<keyof typeof en, string> = {
  "components.loading": "لوڈ ہو رہا ہے",
  "components.errorLabel": "غلطی",
  "components.advance": "پیشگی",
  "components.advanceHint": "گاہک نے پیشگی ادا کیے",
};

export const roman: Record<keyof typeof en, string> = {
  "components.loading": "Load ho raha hai",
  "components.errorLabel": "Ghalti",
  "components.advance": "Advance",
  "components.advanceHint": "gahak ne pehle se ada kiye",
};
