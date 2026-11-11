import type { RequestOptions } from "../client";
import { apiClient } from "../registry";
import { AuditRecord } from "../schemas";
import { apiPath } from "../urls";

/** `GET /entries/{entry_id}/audit`: the change history of one entry. */
export function getEntryAudit(entryId: string, opts?: RequestOptions): Promise<AuditRecord[]> {
  return apiClient().getArray(apiPath`/entries/${entryId}/audit`, AuditRecord, opts);
}

/** `GET /customers/{customer_id}/audit`: the change history of a customer and their entries. */
export function getCustomerAudit(customerId: string, opts?: RequestOptions): Promise<AuditRecord[]> {
  return apiClient().getArray(apiPath`/customers/${customerId}/audit`, AuditRecord, opts);
}
