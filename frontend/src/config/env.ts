/** Backend base URL used when VITE_API_URL is unset or blank (Requirement 1.2). */
export const DEFAULT_API_URL = "http://localhost:8000";

/**
 * Blank, whitespace-only or missing values give DEFAULT_API_URL.
 * Otherwise exactly one trailing "/" is removed (Requirement 1.3).
 */
export function normaliseBaseUrl(raw: string | undefined): string {
  if (raw === undefined || raw.trim() === "") {
    return DEFAULT_API_URL;
  }
  return raw.endsWith("/") ? raw.slice(0, -1) : raw;
}

/** True only for the exact string "true" (Requirements 1.14, 20.3, 20.4). */
export function isDemoBuild(raw: string | undefined): boolean {
  return raw === "true";
}

/** Normalised Backend base URL for this build. */
export function apiBaseUrl(): string {
  return normaliseBaseUrl(import.meta.env.VITE_API_URL);
}

/** Whether this build is a demo build. */
export function demoBuild(): boolean {
  return isDemoBuild(import.meta.env.VITE_DEMO_MODE);
}
