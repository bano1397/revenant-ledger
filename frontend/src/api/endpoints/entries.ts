import type { RequestOptions } from "../client";
import { apiClient } from "../registry";
import { Entry } from "../schemas";

export interface ListEntriesInput {
  customerId?: string;
  status?: "proposed" | "confirmed";
}

/** `GET /entries`: a bare array (F1) ordered by date, creation time and id (F11). */
export function listEntries(input: ListEntriesInput = {}, opts?: RequestOptions): Promise<Entry[]> {
  return apiClient().getArray("/entries", Entry, {
    ...opts,
    query: { customer_id: input.customerId, status: input.status },
  });
}
