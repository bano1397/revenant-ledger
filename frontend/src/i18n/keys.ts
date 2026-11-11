import type { messages } from "./index";

/** Every interface string key: the base keys plus every namespace module. */
export type MessageKey = keyof (typeof messages)["en"];

const PLACEHOLDER = /\{([A-Za-z_][A-Za-z0-9_]*)\}/g;

/** Sorted, de-duplicated placeholder names used in a text. */
export function placeholdersOf(text: string): string[] {
  const names = new Set<string>();
  for (const m of text.matchAll(PLACEHOLDER)) {
    if (m[1] !== undefined) names.add(m[1]);
  }
  return [...names].sort();
}
