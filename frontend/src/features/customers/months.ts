import type { YearMonth } from "./MonthSummary";

/** How many months the customer detail's month picker offers (Requirement 12.9). */
export const PICKER_MONTHS = 12;

/**
 * The `count` calendar months ending with `current`, newest first. Every
 * item is a real month (1..12), so the picker can offer nothing invalid.
 */
export function recentMonths(current: YearMonth, count: number = PICKER_MONTHS): YearMonth[] {
  const out: YearMonth[] = [];
  let { year, month } = current;
  for (let i = 0; i < count; i += 1) {
    out.push({ year, month });
    month -= 1;
    if (month === 0) {
      month = 12;
      year -= 1;
    }
  }
  return out;
}

/** `YYYY-MM`, the option value of one month. */
export function monthKey({ year, month }: YearMonth): string {
  return `${String(year).padStart(4, "0")}-${String(month).padStart(2, "0")}`;
}
