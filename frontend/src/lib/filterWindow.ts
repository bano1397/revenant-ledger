import { SHOW_MORE_STEP, windowItems } from "../api/paging";

export interface Named {
  customer_name: string;
}

/**
 * Device-only search (Requirement 12.5): the items whose `customer_name`
 * contains the trimmed query, ignoring case, in their original order. An
 * empty or blank query returns every item.
 */
export function filterByName<T extends Named>(items: readonly T[], query: string): T[] {
  const needle = query.trim().toLowerCase();
  if (needle === "") return [...items];
  return items.filter((item) => item.customer_name.toLowerCase().includes(needle));
}

export interface FilterWindow<T> {
  /** The cards to render. */
  visible: T[];
  /** Whether "show more" has anything left to reveal among the matches. */
  hasMore: boolean;
  /** The `shown` count after one more "show more". */
  next: number;
  /** True when the query matches no loaded card: show "no customer found" (Requirement 12.16). */
  noMatch: boolean;
  /** True when nothing matches but the Backend has more customers than are loaded (Requirement 12.16). */
  moreHint: boolean;
}

/**
 * Search, then the "show more" window over the matches (Requirements 12.5,
 * 12.14, 12.16). `total` is the Backend's count; it defaults to the loaded count.
 */
export function filterWindow<T extends Named>(
  items: readonly T[],
  query: string,
  shown: number,
  total: number = items.length,
  step: number = SHOW_MORE_STEP,
): FilterWindow<T> {
  const matches = filterByName(items, query);
  const noMatch = matches.length === 0;
  return {
    ...windowItems(matches, shown, step),
    noMatch,
    moreHint: noMatch && total > items.length,
  };
}
