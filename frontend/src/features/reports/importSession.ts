/**
 * The `import_id` of the current Old-Register import, kept for the browser
 * session only (Requirement 15.18). Module state in memory: a reload forgets
 * it, and it is never written to web storage.
 */
let currentImportId: string | null = null;

export function getSessionImportId(): string | null {
  return currentImportId;
}

export function setSessionImportId(id: string | null): void {
  currentImportId = id;
}
