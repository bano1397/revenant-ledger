/**
 * Name_Matcher for Demo Mode: a port of `backend/app/services/name_matcher.py`
 * (Name_Key, integer Levenshtein scoring, match status and the new-customer
 * suggestion), so that customer edits and new customers in the Demo_Store
 * give the same `match` and auto-link as the Backend.
 *
 * Known differences from Python: `casefold()` is approximated by
 * `toLowerCase()` (they differ for a few letters such as "ß"), and Unicode
 * whitespace for `split()`/`strip()` follows JavaScript's `\s`/`trim()`.
 */
import type { MatchCandidate, MatchResult } from "../api/schemas";
import { compareCodePoints } from "./demoFifo";

export const MATCH_MIN_SCORE = 80;
export const MATCH_AMBIGUITY_MARGIN = 10;
export const MATCH_MAX_CANDIDATES = 5;
const MAX_PASSES = 8;

const ZERO_WIDTH = new Set(["\u200b", "\u200c", "\u200d", "\u2060", "\ufeff", "\u200e", "\u200f"]);
const LETTER_FOLD: Record<string, string> = {
  "\u064a": "\u06cc",
  "\u0649": "\u06cc",
  "\u0643": "\u06a9",
  "\u0647": "\u06c1",
  "\u0623": "\u0627",
  "\u0625": "\u0627",
};
const VARIANT_GROUPS: Record<string, readonly string[]> = {
  muhammad: ["muhammad", "mohammad", "muhammed", "mohamed"],
  hussain: ["hussain", "hussein", "husain"],
  ahmad: ["ahmed", "ahmad"],
  ali: ["ali", "aly"],
  khan: ["khan", "khaan"],
};
const VARIANT: Record<string, string> = Object.fromEntries(
  Object.entries(VARIANT_GROUPS).flatMap(([canonical, members]) => members.map((m) => [m, canonical])),
);

function digitToAscii(c: string): string {
  const cp = c.codePointAt(0) as number;
  if (cp >= 0x0660 && cp <= 0x0669) return String(cp - 0x0660);
  if (cp >= 0x06f0 && cp <= 0x06f9) return String(cp - 0x06f0);
  return c;
}

function nameKeyOnce(text: string): string {
  let s = text.normalize("NFKC");
  s = Array.from(s).filter((c) => !ZERO_WIDTH.has(c) && c !== "\u0640").join("");
  s = Array.from(s.normalize("NFD"))
    .filter((c) => !((c >= "\u064b" && c <= "\u065f") || c === "\u0670"))
    .join("")
    .normalize("NFC");
  s = Array.from(s).map((c) => digitToAscii(LETTER_FOLD[c] ?? c)).join("");
  s = s.toLowerCase().normalize("NFKC");
  s = s.replace(/[\p{P}\p{S}]/gu, " ");
  const tokens = s.split(/\s+/u).filter((t) => t !== "");
  return tokens.map((t) => VARIANT[t] ?? t).join(" ");
}

/** Normalised comparison key; repeats until stable (at most 8 passes). */
export function nameKey(text: string): string {
  let current = text;
  for (let i = 0; i < MAX_PASSES; i += 1) {
    const next = nameKeyOnce(current);
    if (next === current) return next;
    current = next;
  }
  return current;
}

function lev(a: string[], b: string[]): number {
  if (a.length === 0) return b.length;
  if (b.length === 0) return a.length;
  let prev = Array.from({ length: b.length + 1 }, (_, j) => j);
  for (let i = 1; i <= a.length; i += 1) {
    const cur = [i];
    for (let j = 1; j <= b.length; j += 1) {
      cur[j] = Math.min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (a[i - 1] === b[j - 1] ? 0 : 1));
    }
    prev = cur;
  }
  return prev[b.length];
}

/** Integer similarity 0..100, rounded half up. */
function sim(a: string, b: string): number {
  const ca = Array.from(a);
  const cb = Array.from(b);
  const m = Math.max(ca.length, cb.length);
  if (m === 0) return 0;
  return Math.floor((200 * (m - lev(ca, cb)) + m) / (2 * m));
}

const tokenSorted = (key: string): string =>
  key
    .split(/\s+/u)
    .filter((t) => t !== "")
    .sort(compareCodePoints)
    .join(" ");

/** 0..100; 100 only when both keys are equal and non-empty. */
export function score(writtenKey: string, candidateKey: string): number {
  if (writtenKey === "" || candidateKey === "") return 0;
  if (writtenKey === candidateKey) return 100;
  return Math.min(99, Math.max(sim(writtenKey, candidateKey), sim(tokenSorted(writtenKey), tokenSorted(candidateKey))));
}

function canReachMin(a: string, b: string): boolean {
  const la = Array.from(a).length;
  const lb = Array.from(b).length;
  const m = Math.max(la, lb);
  if (m === 0) return false;
  return Math.floor((200 * (m - Math.abs(la - lb)) + m) / (2 * m)) >= MATCH_MIN_SCORE;
}

export interface DirectoryEntry {
  customer_id: string;
  customer_name: string;
  created_at: string;
  /** The name first, then aliases oldest first. */
  strings: { text: string; via: "name" | "alias"; key: string }[];
}

/** `CustomerDirectory.load`: non-deleted customers with their aliases. */
export function buildDirectory(
  customers: readonly { id: string; name: string; created_at: string; deleted: boolean }[],
  aliases: readonly { id: string; customer_id: string; alias: string; created_at: string }[],
): DirectoryEntry[] {
  return customers
    .filter((c) => !c.deleted)
    .map((c) => ({
      customer_id: c.id,
      customer_name: c.name,
      created_at: c.created_at,
      strings: [
        { text: c.name, via: "name" as const, key: nameKey(c.name) },
        ...aliases
          .filter((a) => a.customer_id === c.id)
          .sort((x, y) => compareCodePoints(x.created_at, y.created_at) || compareCodePoints(x.id, y.id))
          .map((a) => ({ text: a.alias, via: "alias" as const, key: nameKey(a.alias) })),
      ],
    }));
}

function bestFor(key: string, entry: DirectoryEntry): MatchCandidate | null {
  let best: { s: number; text: string; via: "name" | "alias" } | null = null;
  for (const { text, via, key: candKey } of entry.strings) {
    if (!canReachMin(key, candKey) && key !== candKey) continue;
    const s = score(key, candKey);
    if (s < MATCH_MIN_SCORE) continue;
    if (best === null || s > best.s) best = { s, text, via };
  }
  if (best === null) return null;
  return {
    customer_id: entry.customer_id,
    customer_name: entry.customer_name,
    score: best.s,
    matched_string: best.text,
    matched_via: best.via,
  };
}

/** `match`: blank or unclear text gives `none` with no candidates and no suggestion. */
export function matchName(writtenText: string | null, directory: readonly DirectoryEntry[]): MatchResult {
  if (writtenText === null || writtenText.trim() === "") return { status: "none", candidates: [], suggestion: null };
  const key = nameKey(writtenText);
  const created = new Map(directory.map((e) => [e.customer_id, e.created_at]));
  const scored: MatchCandidate[] = [];
  if (key !== "") {
    for (const entry of directory) {
      const cand = bestFor(key, entry);
      if (cand !== null) scored.push(cand);
    }
  }
  scored.sort(
    (a, b) =>
      b.score - a.score ||
      compareCodePoints(created.get(a.customer_id) ?? "", created.get(b.customer_id) ?? "") ||
      compareCodePoints(a.customer_id, b.customer_id),
  );
  const nExact = scored.filter((c) => c.score === 100).length;
  let status: MatchResult["status"];
  if (nExact >= 2) status = "ambiguous";
  else if (nExact === 1) status = "exact";
  else if (scored.length >= 2 && scored[0].score - scored[1].score <= MATCH_AMBIGUITY_MARGIN) status = "ambiguous";
  else if (scored.length > 0) status = "probable";
  else status = "none";
  return {
    status,
    candidates: scored.slice(0, MATCH_MAX_CANDIDATES),
    suggestion: status === "none" ? { suggestion: "new_customer", proposed_name: writtenText.trim() } : null,
  };
}

/** Only an `exact` match links automatically. */
export const shouldAutoLink = (result: MatchResult): boolean =>
  result.status === "exact" && result.candidates.length >= 1;
