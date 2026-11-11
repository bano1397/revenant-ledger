/**
 * In-memory hand-off of picked files from the Camera/Upload screen to the
 * Old-Register import (Requirements 8.11, 8.12). Module state only: nothing
 * is written to web storage, IndexedDB, a cache or a service worker, and a
 * page reload drops the files.
 */
let pending: File[] = [];

/** Replaces the waiting files with `files` (a copy of the list). */
export function setPendingImportFiles(files: readonly File[]): void {
  pending = [...files];
}

/** The waiting files, without removing them. */
export function peekPendingImportFiles(): File[] {
  return [...pending];
}

/** Drops the waiting files. */
export function clearPendingImportFiles(): void {
  pending = [];
}

/** Returns the waiting files and removes them from the holder. */
export function takePendingImportFiles(): File[] {
  const files = pending;
  pending = [];
  return files;
}
