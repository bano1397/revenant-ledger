/**
 * Demo_Fixture validation (Requirements 20.15, 20.17, 20.18, 20.23, 20.24).
 *
 * `validateFixture` runs before Demo Mode starts. It parses every recorded
 * response with the same zod schemas as live responses and adds the checks a
 * schema cannot express: safe-integer paisa everywhere, the Lantern_Glow
 * content of Requirement 20.18, bundled assets, no API key, and honest
 * provenance (a `sample_data` fixture never claims a live read).
 */
import { z } from "zod";
import * as S from "../api/schemas";
import { DEMO_ASSET_URLS } from "./assetUrls";

export const LIVE_SOURCE = "live_gemini";
export const SAMPLE_SOURCE = "sample_data";
export const LIVE_LABEL = "live Gemini read";
export const SAMPLE_LABEL = "sample data";

const ErrorEntry = z.object({
  status: z.number().int().min(400).max(599),
  body: z.looseObject({
    error_code: z.string(),
    message: z.string(),
    message_ur: z.string(),
  }),
});

export const DemoFixture = z.object({
  recorded_at: z.string(),
  reference_date: z.string(),
  source: z.enum([LIVE_SOURCE, SAMPLE_SOURCE]),
  source_label: z.string(),
  reader_model: z.string().nullable(),
  recorded_on: z.string(),
  sample_origin: z.record(z.string(), z.string()).optional(),
  page: S.PageWithRows,
  rows: z.array(S.PageRow),
  customer_matches: z.record(z.string(), S.MatchResult),
  customers: z.array(S.Customer),
  entries: z.array(S.Entry),
  balances: z.array(S.Balance),
  summary: S.MonthlySummary,
  reminder_candidates: S.paginated(S.Candidate),
  reminder_settings: z.record(z.string(), S.ReminderSettings),
  reminder_draft: S.Reminder,
  reminder_approved: S.Reminder,
  errors: z.record(z.string(), ErrorEntry),
  assets: z.object({
    page_photo: z.string(),
    crops: z.record(z.string(), z.string()),
    proof: z.string(),
  }),
});

export type DemoFixture = z.infer<typeof DemoFixture>;

export type FixtureValidation =
  | { ok: true; fixture: DemoFixture }
  | { ok: false; problems: string[] };

const ISO_DATE = /^(\d{4})-(\d{2})-(\d{2})$/;
// "live" as a word (also inside "live_gemini"), not inside "deliver" or "olive".
const LIVE_CLAIM = /(^|[^a-z])live([^a-z]|$)/i;
const SECRET_PATTERNS: readonly RegExp[] = [
  /AIza[0-9A-Za-z_-]{20,}/, // Google API key
  /x-goog-api-key/i,
  /\bBearer\s+[A-Za-z0-9._-]{10,}/,
  /GEMINI_API_KEY\s*[=:]/,
];
const ROW_FIELDS = ["date", "customer", "item", "amount_paisa", "type"] as const;

export function isIsoDate(value: unknown): boolean {
  if (typeof value !== "string") return false;
  const m = ISO_DATE.exec(value);
  if (!m) return false;
  const [y, mo, d] = [Number(m[1]), Number(m[2]), Number(m[3])];
  const date = new Date(Date.UTC(y, mo - 1, d));
  return date.getUTCFullYear() === y && date.getUTCMonth() === mo - 1 && date.getUTCDate() === d;
}

/** Every `*_paisa` value (or a row FieldState's `current`/`ai`) is a safe integer or null. */
export function paisaProblems(node: unknown, path = "$"): string[] {
  const problems: string[] = [];
  const visit = (value: unknown, here: string): void => {
    if (Array.isArray(value)) {
      value.forEach((item, i) => visit(item, `${here}[${i}]`));
      return;
    }
    if (value === null || typeof value !== "object") return;
    for (const [key, child] of Object.entries(value)) {
      const at = `${here}.${key}`;
      if (key.endsWith("_paisa")) {
        const targets: [string, unknown][] =
          child !== null && typeof child === "object" && !Array.isArray(child)
            ? [
                [`${at}.current`, (child as Record<string, unknown>).current],
                [`${at}.ai`, (child as Record<string, unknown>).ai],
              ]
            : [[at, child]];
        for (const [where, n] of targets) {
          if (n !== null && n !== undefined && !Number.isSafeInteger(n)) {
            problems.push(`${where} is not a safe integer: ${JSON.stringify(n)}`);
          }
        }
      }
      visit(child, at);
    }
  };
  visit(node, path);
  return problems;
}

/** Every string value in the fixture, with its JSON path. */
export function stringValues(node: unknown, path = "$"): [string, string][] {
  if (typeof node === "string") return [[path, node]];
  if (Array.isArray(node)) return node.flatMap((v, i) => stringValues(v, `${path}[${i}]`));
  if (node !== null && typeof node === "object") {
    return Object.entries(node).flatMap(([k, v]) => stringValues(v, `${path}.${k}`));
  }
  return [];
}

export function secretProblems(raw: unknown): string[] {
  const text = JSON.stringify(raw) ?? "";
  return SECRET_PATTERNS.filter((p) => p.test(text)).map(
    (p) => `fixture contains something that looks like a secret (${p.source})`,
  );
}

/** Honest provenance (Requirement 20.15 amendment) and ISO dates. */
export function metadataProblems(raw: unknown): string[] {
  if (raw === null || typeof raw !== "object") return ["fixture is not an object"];
  const f = raw as Record<string, unknown>;
  const problems: string[] = [];
  if (f.source === SAMPLE_SOURCE) {
    if (f.source_label !== SAMPLE_LABEL) {
      problems.push(`sample_data fixture must have source_label "${SAMPLE_LABEL}"`);
    }
    for (const [where, text] of stringValues(raw)) {
      if (LIVE_CLAIM.test(text)) problems.push(`sample_data fixture claims a live read at ${where}`);
    }
  } else if (f.source === LIVE_SOURCE) {
    if (f.source_label !== LIVE_LABEL) {
      problems.push(`live_gemini fixture must have source_label "${LIVE_LABEL}"`);
    }
    if ("sample_origin" in f) problems.push("live_gemini fixture must not carry sample_origin");
  } else {
    problems.push(`source must be "${LIVE_SOURCE}" or "${SAMPLE_SOURCE}"`);
  }
  for (const key of ["recorded_on", "recorded_at", "reference_date"]) {
    if (!isIsoDate(f[key])) problems.push(`${key} must be an ISO date (YYYY-MM-DD)`);
  }
  return problems;
}

/** Requirements 20.17 and 20.18: the recorded responses the demo needs. */
export function contentProblems(fx: DemoFixture): string[] {
  const problems: string[] = [];
  const { rows } = fx;
  if (rows.length === 0) problems.push("rows is empty");
  const rowIds = new Set(rows.map((r) => r.row_id));
  const pageRowIds = new Set(fx.page.rows.map((r) => r.row_id));
  if (rowIds.size !== pageRowIds.size || [...rowIds].some((id) => !pageRowIds.has(id))) {
    problems.push("page.rows and rows do not hold the same rows");
  }
  const fields = rows.flatMap((r) => ROW_FIELDS.map((name) => r.fields[name]));
  if (!fields.some((f) => f.confidence === "low")) problems.push("no field with confidence 'low'");
  if (!fields.some((f) => f.unclear)) problems.push("no 'unclear' field");
  if (!rows.some((r) => r.customer_link.link_status === "unresolved")) {
    problems.push("no row with customer_link.link_status 'unresolved'");
  }
  for (const id of Object.keys(fx.customer_matches)) {
    if (!rowIds.has(id)) problems.push(`customer_matches has unknown row ${id}`);
  }
  if (fx.reminder_draft.status !== "draft") problems.push("reminder_draft is not a draft");
  if (fx.reminder_approved.status !== "approved") problems.push("reminder_approved is not approved");
  if (fx.reminder_approved.share.share_text === null) {
    problems.push("reminder_approved has no Share_Object text");
  }
  for (const id of rowIds) {
    if (!(id in fx.assets.crops)) problems.push(`no crop asset for row ${id}`);
  }
  return problems;
}

export function assetProblems(
  fx: DemoFixture,
  available: Readonly<Record<string, string>>,
): string[] {
  const names = [fx.assets.page_photo, fx.assets.proof, ...Object.values(fx.assets.crops)];
  return names.filter((n) => !(n in available)).map((n) => `asset file missing: ${n}`);
}

export function validateFixture(
  raw: unknown,
  assets: Readonly<Record<string, string>> = DEMO_ASSET_URLS,
): FixtureValidation {
  const problems = [...paisaProblems(raw), ...secretProblems(raw), ...metadataProblems(raw)];
  const parsed = DemoFixture.safeParse(raw);
  if (!parsed.success) {
    for (const issue of parsed.error.issues) {
      problems.push(`schema: ${issue.path.join(".") || "$"}: ${issue.message}`);
    }
    return { ok: false, problems };
  }
  problems.push(...contentProblems(parsed.data), ...assetProblems(parsed.data, assets));
  return problems.length === 0 ? { ok: true, fixture: parsed.data } : { ok: false, problems };
}
