import { displayText } from "../lib/text";

export interface IsolatedTextProps {
  /** Backend text (name, item, message), shown exactly as returned (Requirement 4.13). */
  text: string;
  className?: string;
}

/**
 * Bidi-isolated value: `dir="auto"` plus `unicode-bidi: isolate`, so mixed
 * Urdu, Latin and digits keep their order inside any Language (Requirement 4.12).
 * Whitespace and line breaks are preserved; long words wrap instead of scrolling.
 */
export function IsolatedText({ text, className = "" }: IsolatedTextProps) {
  return (
    <span
      dir="auto"
      style={{ unicodeBidi: "isolate" }}
      className={`whitespace-pre-wrap break-words ${className}`.trim()}
    >
      {displayText(text)}
    </span>
  );
}
