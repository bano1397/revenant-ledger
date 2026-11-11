import type { RequestOptions } from "../client";
import { apiClient } from "../registry";
import { Page, PageWithRows, type Paginated, type PageStatus } from "../schemas";
import { apiPath } from "../urls";

export interface UploadPageInput {
  file: Blob;
  /** Sent as the raw form text; the Backend validates it (INVALID_YEAR). */
  year?: string;
  pageNumber?: string;
  allowDuplicate?: boolean;
}

/** `POST /pages` (201): store the photo and read it in one request (F4), 60 s limit. */
export function uploadPage(input: UploadPageInput, opts?: Pick<RequestOptions, "signal">): Promise<PageWithRows> {
  const form = new FormData();
  form.append("file", input.file);
  if (input.year !== undefined && input.year.trim() !== "") form.append("year", input.year.trim());
  if (input.pageNumber !== undefined && input.pageNumber.trim() !== "") form.append("page_number", input.pageNumber.trim());
  if (input.allowDuplicate) form.append("allow_duplicate", "true");
  return apiClient().upload("/pages", form, PageWithRows, opts);
}

export interface ListPagesInput {
  limit?: number;
  offset?: number;
  status?: PageStatus;
}

/** `GET /pages` (Paginated). */
export function listPages(input: ListPagesInput = {}, opts?: RequestOptions): Promise<Paginated<Page>> {
  return apiClient().getPage("/pages", Page, { ...opts, query: { ...input } });
}

/** `GET /pages/{page_id}`. */
export function getPage(pageId: string, opts?: RequestOptions): Promise<Page> {
  return apiClient().get(apiPath`/pages/${pageId}`, Page, opts);
}

/** `POST /pages/{page_id}/read`: read a stored photo again, never re-uploading (F4). */
export function readPage(pageId: string, opts?: RequestOptions): Promise<PageWithRows> {
  return apiClient().send("POST", apiPath`/pages/${pageId}/read`, undefined, PageWithRows, opts);
}

/** Path of `GET /pages/{page_id}/image`, for `resolveImageUrl`. */
export function pageImagePath(pageId: string): string {
  return apiPath`/pages/${pageId}/image`;
}
