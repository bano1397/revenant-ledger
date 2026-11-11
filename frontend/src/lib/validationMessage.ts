import type { MessageKey, TemplateParams } from "../i18n";

/** An i18n key plus its values; the screen renders it in the active Language. */
export interface ValidationMessage {
  key: MessageKey;
  params?: TemplateParams;
}

/** A failed check: a machine reason and the inline message to show. */
export interface Invalid<R extends string> {
  ok: false;
  reason: R;
  message: ValidationMessage;
}

/** Number of Unicode code points, matching the Backend's `len()` on text. */
export function codePointLength(text: string): number {
  return Array.from(text).length;
}
