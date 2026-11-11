/** Types for scripts/lighthouse-lib.mjs, so the TypeScript tests can import it. */

export declare const FRONTEND_PORT: number;
export declare const MOCK_PORT: number;
export declare const FRONTEND_URL: string;
export declare const MOCK_URL: string;
export declare const ALLOWED_ORIGINS: readonly string[];
export declare const MIN_SCORE: number;
export declare const READY_TIMEOUT_MS: number;
export declare const RUN_TIMEOUT_MS: number;
export declare const FIXTURE_PAGE_ID: string;
export declare const SCREENS: readonly { screen: string; path: string }[];
export declare const LANGUAGES: readonly { language: string; chromeLang: string; docLang: string }[];
export declare const ANDROID_USER_AGENT: string;
export declare const SCREEN_EMULATION: Readonly<{
  mobile: boolean;
  width: number;
  height: number;
  deviceScaleFactor: number;
  disabled: boolean;
}>;

export interface RunSpec {
  screen: string;
  path: string;
  url: string;
  language: string;
  chromeLang: string;
  docLang: string;
}
export interface FailedAudit {
  id: string;
  title: string;
}
export interface RunResult {
  screen: string;
  language: string;
  score: number | null;
  failedAudits: FailedAudit[];
}
/** The subset of a Lighthouse result the library reads. */
export interface LhrLike {
  categories?: { accessibility?: { score: number | null; auditRefs: { id: string; weight: number }[] } };
  audits?: Record<string, { id: string; title: string; score: number | null; details?: { items?: { url?: unknown }[] } }>;
}

export declare function chromeFlags(chromeLang: string): string[];
export declare function lighthouseFlags(port: number): Record<string, unknown> & {
  port: number;
  onlyCategories: string[];
  formFactor: string;
  screenEmulation: typeof SCREEN_EMULATION;
  emulatedUserAgent: string;
};
export declare function buildRunMatrix(baseUrl?: string): RunSpec[];
export declare function toScore(categoryScore: unknown): number | null;
export declare function failedAudits(lhr: LhrLike | undefined): FailedAudit[];
export declare function disallowedRequests(lhr: LhrLike | undefined, allowed?: readonly string[]): string[];
export declare function runResult(run: Pick<RunSpec, "screen" | "language">, lhr: LhrLike | undefined): RunResult;
export declare function formatRunLine(r: Pick<RunResult, "screen" | "language" | "score">): string;
export declare function formatMarkdownRow(r: Pick<RunResult, "screen" | "language" | "score">): string;
export declare function formatFailure(r: RunResult): string;
export declare function summarise(
  results: RunResult[],
  expectedRuns?: number,
): { lines: string[]; markdown: string[]; failures: RunResult[]; failureLines: string[]; ok: boolean };
