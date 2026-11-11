import type { RequestOptions } from "../client";
import { apiClient } from "../registry";
import { Balance } from "../schemas";
import { apiPath } from "../urls";

/** `GET /balances`: a bare array (F1) in the Backend order (F10); never re-sorted. */
export function listBalances(opts?: RequestOptions): Promise<Balance[]> {
  return apiClient().getArray("/balances", Balance, opts);
}

/** `GET /balances/{customer_id}`. */
export function getBalance(customerId: string, opts?: RequestOptions): Promise<Balance> {
  return apiClient().get(apiPath`/balances/${customerId}`, Balance, opts);
}
