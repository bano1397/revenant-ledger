import type { RequestOptions } from "../client";
import { apiClient } from "../registry";
import { AuditReport, Import, RegenerateReports } from "../schemas";
import { apiPath } from "../urls";

export interface CreateImportInput {
  files: readonly Blob[];
  /** Raw form text; the Backend validates it (INVALID_YEAR). */
  year?: string;
}

/** `POST /imports` (202), multipart with one `files` part per page, 60 s limit. */
export function createImport(input: CreateImportInput, opts?: Pick<RequestOptions, "signal">): Promise<Import> {
  const form = new FormData();
  for (const file of input.files) form.append("files", file);
  if (input.year !== undefined && input.year.trim() !== "") form.append("year", input.year.trim());
  return apiClient().upload("/imports", form, Import, opts);
}

/** `GET /imports/{import_id}`. */
export function getImport(importId: string, opts?: RequestOptions): Promise<Import> {
  return apiClient().get(apiPath`/imports/${importId}`, Import, opts);
}

/** `POST /imports/{import_id}/resume`: 202 when pages were requeued, 200 when none were pending. */
export function resumeImport(importId: string, opts?: RequestOptions): Promise<Import> {
  return apiClient().send("POST", apiPath`/imports/${importId}/resume`, undefined, Import, opts);
}

/** `POST /imports/{import_id}/audit-reports?reference_date=`. */
export function regenerateAuditReports(
  importId: string,
  referenceDate?: string,
  opts?: RequestOptions,
): Promise<RegenerateReports> {
  return apiClient().send("POST", apiPath`/imports/${importId}/audit-reports`, undefined, RegenerateReports, {
    ...opts,
    query: { reference_date: referenceDate },
  });
}

/** `GET /pages/{page_id}/audit-report`. */
export function getPageAuditReport(pageId: string, opts?: RequestOptions): Promise<AuditReport> {
  return apiClient().get(apiPath`/pages/${pageId}/audit-report`, AuditReport, opts);
}
