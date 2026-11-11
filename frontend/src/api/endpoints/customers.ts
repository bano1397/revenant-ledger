import type { RequestOptions } from "../client";
import { apiClient } from "../registry";
import { Customer, MatchResult } from "../schemas";
import { apiPath } from "../urls";

/** `GET /customers`: a bare array (F1), no `limit` or `offset`. */
export function listCustomers(opts?: RequestOptions): Promise<Customer[]> {
  return apiClient().getArray("/customers", Customer, opts);
}

/** `POST /customers` (201). */
export function createCustomer(name: string, opts?: RequestOptions): Promise<Customer> {
  return apiClient().send("POST", "/customers", { name }, Customer, opts);
}

/** `GET /customers/{customer_id}`. */
export function getCustomer(customerId: string, opts?: RequestOptions): Promise<Customer> {
  return apiClient().get(apiPath`/customers/${customerId}`, Customer, opts);
}

/** `PATCH /customers/{customer_id}`: rename. */
export function renameCustomer(customerId: string, name: string, opts?: RequestOptions): Promise<Customer> {
  return apiClient().send("PATCH", apiPath`/customers/${customerId}`, { name }, Customer, opts);
}

/** `GET /customer-matches?name=`. */
export function matchCustomerName(name: string, opts?: RequestOptions): Promise<MatchResult> {
  return apiClient().get("/customer-matches", MatchResult, { ...opts, query: { name } });
}
