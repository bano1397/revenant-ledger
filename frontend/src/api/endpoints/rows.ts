import type { RequestOptions } from "../client";
import { loadAll, MAX_LIMIT } from "../paging";
import { apiClient } from "../registry";
import {
  ConfirmAllResponse,
  CustomerActionResponse,
  MatchResult,
  PageRow,
  RowEditResponse,
  type EntryType,
  type Paginated,
  type RowStatus,
} from "../schemas";
import { apiPath } from "../urls";

/** A row edit: the fields to change. Screens send exactly one (Property 23). */
export type RowPatch = Partial<{
  date: string;
  customer: string;
  item: string;
  amount_paisa: number;
  type: EntryType;
}>;

export type CustomerActionBody =
  | { action: "link"; customer_id: string; save_alias: boolean }
  | { action: "create_new"; name?: string; save_alias: boolean };

export type ConfirmAllBody = { acknowledge_total_mismatch?: boolean };

const rowPath = (pageId: string, rowId: string) => apiPath`/pages/${pageId}/rows/${rowId}`;

export interface ListRowsInput {
  limit?: number;
  offset?: number;
  status?: RowStatus;
}

/** `GET /pages/{page_id}/rows` (Paginated). */
export function listRows(pageId: string, input: ListRowsInput = {}, opts?: RequestOptions): Promise<Paginated<PageRow>> {
  return apiClient().getPage(apiPath`/pages/${pageId}/rows`, PageRow, { ...opts, query: { ...input } });
}

/** Every row of a page, `limit=200` per request (F7). */
export function loadAllRows(pageId: string, opts?: RequestOptions): Promise<{ items: PageRow[]; total: number }> {
  return loadAll((limit, offset) => listRows(pageId, { limit, offset }, opts), MAX_LIMIT);
}

/** `GET /pages/{page_id}/rows/{row_id}`. */
export function getRow(pageId: string, rowId: string, opts?: RequestOptions): Promise<PageRow> {
  return apiClient().get(rowPath(pageId, rowId), PageRow, opts);
}

/** `PATCH /pages/{page_id}/rows/{row_id}`; a Correction_Record failure arrives as a notice. */
export function patchRow(pageId: string, rowId: string, patch: RowPatch, opts?: RequestOptions): Promise<RowEditResponse> {
  return apiClient().send("PATCH", rowPath(pageId, rowId), patch, RowEditResponse, opts);
}

/** `POST /pages/{page_id}/rows/{row_id}/confirm`. */
export function confirmRow(pageId: string, rowId: string, opts?: RequestOptions): Promise<PageRow> {
  return apiClient().send("POST", `${rowPath(pageId, rowId)}/confirm`, undefined, PageRow, opts);
}

/** `POST /pages/{page_id}/rows/{row_id}/reject`. */
export function rejectRow(pageId: string, rowId: string, opts?: RequestOptions): Promise<PageRow> {
  return apiClient().send("POST", `${rowPath(pageId, rowId)}/reject`, undefined, PageRow, opts);
}

/** `POST /pages/{page_id}/rows/{row_id}/restore`. */
export function restoreRow(pageId: string, rowId: string, opts?: RequestOptions): Promise<PageRow> {
  return apiClient().send("POST", `${rowPath(pageId, rowId)}/restore`, undefined, PageRow, opts);
}

/** `GET /pages/{page_id}/rows/{row_id}/customer-matches`. */
export function getRowMatches(pageId: string, rowId: string, opts?: RequestOptions): Promise<MatchResult> {
  return apiClient().get(`${rowPath(pageId, rowId)}/customer-matches`, MatchResult, opts);
}

/** `POST /pages/{page_id}/rows/{row_id}/customer`: 200 for `link`, 201 for `create_new` (F5). */
export function customerAction(
  pageId: string,
  rowId: string,
  body: CustomerActionBody,
  opts?: RequestOptions,
): Promise<CustomerActionResponse> {
  return apiClient().send("POST", `${rowPath(pageId, rowId)}/customer`, body, CustomerActionResponse, opts);
}

/** Path of `GET /pages/{page_id}/rows/{row_id}/crop` (rows also carry it as `crop_url`). */
export function cropPath(pageId: string, rowId: string): string {
  return `${rowPath(pageId, rowId)}/crop`;
}

/** `POST /pages/{page_id}/confirm-all`. */
export function confirmAll(pageId: string, body: ConfirmAllBody = {}, opts?: RequestOptions): Promise<ConfirmAllResponse> {
  return apiClient().send("POST", apiPath`/pages/${pageId}/confirm-all`, body, ConfirmAllResponse, opts);
}
