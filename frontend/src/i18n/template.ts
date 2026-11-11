/**
 * Placeholder rendering for interface and Error_Catalog texts.
 *
 * - `{name}` is replaced by `params[name]` (numbers become their decimal string).
 * - `[[ ... ]]` is an optional clause: it is dropped when any `{name}` inside it
 *   has no value.
 * - A `{name}` outside a clause with no value is dropped together with the
 *   nearest whitespace.
 * - Stray `{`, `}`, `[[` and `]]` in the template text are removed, so no
 *   placeholder token is ever visible (Requirement 3.7). Parameter values are
 *   inserted unchanged.
 */
export type TemplateParams = Readonly<Record<string, string | number | null | undefined>>;

type Part = { kind: "text"; text: string } | { kind: "value"; text: string } | { kind: "gap" };

const CLAUSE_OR_PLACEHOLDER = /\[\[([\s\S]*?)\]\]|\{([A-Za-z_][A-Za-z0-9_]*)\}/g;
const PLACEHOLDER = /\{([A-Za-z_][A-Za-z0-9_]*)\}/g;
const STRAY_TOKENS = /\[\[|\]\]|[{}]/g;

function valueOf(params: TemplateParams, name: string): string | undefined {
  const v = params[name];
  if (v === undefined || v === null) return undefined;
  return typeof v === "number" ? String(v) : v;
}

function cleanText(text: string): Part {
  return { kind: "text", text: text.replace(STRAY_TOKENS, "") };
}

/** Splits a clause-free template into text and value parts; undefined if a value is missing. */
function fillAll(tpl: string, params: TemplateParams): Part[] | undefined {
  const parts: Part[] = [];
  let last = 0;
  for (const m of tpl.matchAll(PLACEHOLDER)) {
    const value = valueOf(params, m[1] ?? "");
    if (value === undefined) return undefined;
    parts.push(cleanText(tpl.slice(last, m.index)), { kind: "value", text: value });
    last = m.index + m[0].length;
  }
  parts.push(cleanText(tpl.slice(last)));
  return parts;
}

function tokenise(tpl: string, params: TemplateParams): Part[] {
  const parts: Part[] = [];
  let last = 0;
  for (const m of tpl.matchAll(CLAUSE_OR_PLACEHOLDER)) {
    parts.push(cleanText(tpl.slice(last, m.index)));
    last = m.index + m[0].length;
    if (m[1] !== undefined) {
      const inner = fillAll(m[1], params);
      if (inner === undefined) parts.push({ kind: "gap" });
      else parts.push(...inner);
      continue;
    }
    const value = valueOf(params, m[2] ?? "");
    parts.push(value === undefined ? { kind: "gap" } : { kind: "value", text: value });
  }
  parts.push(cleanText(tpl.slice(last)));
  return parts;
}

/** Removes each gap with at most one adjacent whitespace character of template text. */
function closeGaps(parts: Part[]): string {
  for (let i = 0; i < parts.length; i += 1) {
    if (parts[i]?.kind !== "gap") continue;
    const prev = parts[i - 1];
    const next = parts[i + 1];
    const leftWs = prev?.kind === "text" && /\s$/.test(prev.text);
    const rightWs = next?.kind === "text" && /^\s/.test(next.text);
    if (leftWs && !rightWs && prev?.kind === "text") {
      prev.text = prev.text.slice(0, -1);
    } else if (rightWs && next?.kind === "text") {
      next.text = next.text.slice(1);
    }
  }
  return parts.map((p) => (p.kind === "gap" ? "" : p.text)).join("");
}

export function renderTemplate(tpl: string, params: TemplateParams = {}): string {
  return closeGaps(tokenise(tpl, params));
}
