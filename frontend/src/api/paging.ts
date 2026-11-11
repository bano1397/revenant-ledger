import { ApiError, clientValidationError } from "./errors";
import type { Paginated } from "./schemas";

export type QueryValue = string | number | boolean | undefined;
export type Query = Record<string, QueryValue>;

/** Largest page the Backend accepts (F7). Rows are loaded with this limit. */
export const MAX_LIMIT = 200;
/** "Show more" step for client-side windows over bare arrays (F1). */
export const SHOW_MORE_STEP = 50;

/**
 * `?a=1&b=x` from a parameter map, or "" when nothing is set. `undefined`
 * values are skipped, strings are URL-encoded, numbers must be non-negative
 * safe integers or a VALIDATION_ERROR is thrown (Requirement 2.11, F7).
 */
export function buildQuery(params: Query = {}): string {
  const parts: string[] = [];
  for (const [key, value] of Object.entries(params)) {
    if (value === undefined) continue;
    if (typeof value === "number" && !(Number.isSafeInteger(value) && value >= 0)) {
      throw clientValidationError(key);
    }
    parts.push(`${encodeURIComponent(key)}=${encodeURIComponent(String(value))}`);
  }
  return parts.length === 0 ? "" : `?${parts.join("&")}`;
}

/**
 * Load every item of a Paginated endpoint, `limit` items per request, in
 * source order. Stops when `total` items are loaded or a page comes back
 * empty. A failing page is rethrown with the items loaded so far in
 * `error.partial`.
 */
export async function loadAll<T>(
  fetchPage: (limit: number, offset: number) => Promise<Paginated<T>>,
  limit: number = MAX_LIMIT,
): Promise<{ items: T[]; total: number }> {
  if (!(Number.isSafeInteger(limit) && limit >= 1 && limit <= MAX_LIMIT)) throw clientValidationError("limit");
  const items: T[] = [];
  let total = 0;
  for (;;) {
    let page: Paginated<T>;
    try {
      page = await fetchPage(limit, items.length);
    } catch (error) {
      if (error instanceof ApiError) error.partial = [...items];
      throw error;
    }
    total = page.total;
    items.push(...page.items);
    if (page.items.length === 0 || items.length >= total) break;
  }
  return { items, total };
}

/**
 * The first `shown` items of a loaded list and whether more remain
 * (Property 26). `next` is the `shown` count after one more "show more".
 */
export function windowItems<T>(
  items: readonly T[],
  shown: number,
  step: number = SHOW_MORE_STEP,
): { visible: T[]; hasMore: boolean; next: number } {
  const count = Math.max(0, Math.floor(shown));
  return {
    visible: items.slice(0, count),
    hasMore: count < items.length,
    next: Math.min(items.length, count + Math.max(1, Math.floor(step))),
  };
}
