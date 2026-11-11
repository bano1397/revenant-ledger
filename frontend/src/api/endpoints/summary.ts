import type { RequestOptions } from "../client";
import { apiClient } from "../registry";
import { MonthlySummary } from "../schemas";

export interface SummaryInput {
  year: number;
  /** 1..12 */
  month: number;
  customerId?: string;
}

/** `GET /summary?year=&month=&customer_id=` (F11: the only source of month totals). */
export function getSummary(input: SummaryInput, opts?: RequestOptions): Promise<MonthlySummary> {
  return apiClient().get("/summary", MonthlySummary, {
    ...opts,
    query: { year: input.year, month: input.month, customer_id: input.customerId },
  });
}
