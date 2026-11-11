/**
 * The only module that touches web storage. It holds exactly three keys and
 * nothing else (Requirements 16.4, 16.5). Every access is wrapped in
 * try/catch so blocked or full storage never breaks the app (Requirement 4.7).
 */
export const STORAGE_KEYS = {
  lang: "gk.lang",
  urduDigits: "gk.urduDigits",
  voiceNotice: "gk.voiceNotice",
} as const;

function read(key: string): string | null {
  try {
    return window.localStorage.getItem(key);
  } catch {
    return null;
  }
}

function write(key: string, value: string): void {
  try {
    window.localStorage.setItem(key, value);
  } catch {
    // Storage blocked or full: the choice simply is not remembered.
  }
}

/** Raw stored Language value; validation happens in `resolveInitialLanguage`. */
export function getLanguage(): string | null {
  return read(STORAGE_KEYS.lang);
}

export function setLanguage(lang: string): void {
  write(STORAGE_KEYS.lang, lang);
}

export function getUrduDigits(): boolean {
  return read(STORAGE_KEYS.urduDigits) === "1";
}

export function setUrduDigits(on: boolean): void {
  write(STORAGE_KEYS.urduDigits, on ? "1" : "0");
}

export function getVoiceAccepted(): boolean {
  return read(STORAGE_KEYS.voiceNotice) === "1";
}

export function setVoiceAccepted(): void {
  write(STORAGE_KEYS.voiceNotice, "1");
}
