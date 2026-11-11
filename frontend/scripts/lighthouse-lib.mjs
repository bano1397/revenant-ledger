/**
 * Pure parts of `npm run lighthouse` (Requirement 19). No I/O here, so Vitest
 * can test the run matrix, the score formatting and the failure aggregation.
 */

export const FRONTEND_PORT = 3000;
export const MOCK_PORT = 8787;
export const FRONTEND_URL = `http://localhost:${FRONTEND_PORT}`;
export const MOCK_URL = `http://localhost:${MOCK_PORT}`;
/** The only origins a run may request (Requirement 19.5). */
export const ALLOWED_ORIGINS = Object.freeze([FRONTEND_URL, MOCK_URL]);

export const MIN_SCORE = 90;
export const READY_TIMEOUT_MS = 30_000;
export const RUN_TIMEOUT_MS = 120_000;

/** The page id of the Mock_Backend fixture page (`ids.page` in tests/mock-backend/fixtures.ts). */
export const FIXTURE_PAGE_ID = "page-0001";

/** The six screens plus `/privacy`, in run order. */
export const SCREENS = Object.freeze([
  { screen: "Scan", path: "/" },
  { screen: "Page Review", path: `/pages/${FIXTURE_PAGE_ID}` },
  { screen: "Customers", path: "/customers" },
  { screen: "Reminders", path: "/reminders" },
  { screen: "Ask", path: "/ask" },
  { screen: "Reports", path: "/reports" },
  { screen: "Privacy", path: "/privacy" },
]);

/**
 * The two measured Languages. `chromeLang` is passed to Chrome as `--lang`, so the
 * app's own browser-language rule picks the Language; `docLang` is the `<html lang>`
 * the app must then set.
 */
export const LANGUAGES = Object.freeze([
  { language: "Urdu", chromeLang: "ur-PK", docLang: "ur" },
  { language: "English", chromeLang: "en-US", docLang: "en" },
]);

export const ANDROID_USER_AGENT =
  "Mozilla/5.0 (Linux; Android 11; moto g power (2022)) AppleWebKit/537.36 " +
  "(KHTML, like Gecko) Chrome/130.0.0.0 Mobile Safari/537.36";

/** Mobile profile: 360 by 640 CSS pixels with an Android user agent (Requirement 19.5). */
export const SCREEN_EMULATION = Object.freeze({
  mobile: true,
  width: 360,
  height: 640,
  deviceScaleFactor: 2,
  disabled: false,
});

/**
 * Chrome flags. `--host-resolver-rules` makes every host name except `localhost`
 * unresolvable, so neither the page nor Chrome itself can reach a third-party host.
 */
export function chromeFlags(chromeLang) {
  return [
    "--headless=new",
    `--lang=${chromeLang}`,
    `--accept-lang=${chromeLang}`,
    "--host-resolver-rules=MAP * ~NOTFOUND , EXCLUDE localhost",
    "--disable-background-networking",
    "--disable-component-update",
    "--disable-sync",
    "--disable-default-apps",
    "--disable-extensions",
    "--disable-features=Translate,OptimizationHints,MediaRouter,AutofillServerCommunication",
    "--no-first-run",
    "--no-default-browser-check",
  ];
}

/** Lighthouse flags for one run against Chrome on `port`. */
export function lighthouseFlags(port) {
  return {
    port,
    output: "json",
    logLevel: "error",
    onlyCategories: ["accessibility"],
    // Opt-in extra audit (not part of the category score) used to prove which hosts were requested.
    onlyAudits: ["network-requests"],
    formFactor: "mobile",
    screenEmulation: { ...SCREEN_EMULATION },
    emulatedUserAgent: ANDROID_USER_AGENT,
    throttlingMethod: "provided",
    disableFullPageScreenshot: true,
    maxWaitForLoad: 60_000,
  };
}

/** The 7 routes times 2 Languages = 14 runs, Urdu first. */
export function buildRunMatrix(baseUrl = FRONTEND_URL) {
  return LANGUAGES.flatMap((lang) =>
    SCREENS.map(({ screen, path }) => ({
      screen,
      path,
      url: `${baseUrl}${path}`,
      language: lang.language,
      chromeLang: lang.chromeLang,
      docLang: lang.docLang,
    })),
  );
}

/** Lighthouse category score (0..1 or null) as an integer 0..100, or null if absent. */
export function toScore(categoryScore) {
  if (typeof categoryScore !== "number" || !Number.isFinite(categoryScore)) return null;
  return Math.min(100, Math.max(0, Math.round(categoryScore * 100)));
}

/** The accessibility audits that count toward the score and did not pass. */
export function failedAudits(lhr) {
  const refs = lhr?.categories?.accessibility?.auditRefs ?? [];
  return refs
    .filter((ref) => ref.weight > 0)
    .map((ref) => lhr.audits?.[ref.id])
    .filter((audit) => audit && typeof audit.score === "number" && audit.score < 1)
    .map((audit) => ({ id: audit.id, title: audit.title }));
}

/** Requested URLs whose origin is not allowed (data:, blob: and about: are local). */
export function disallowedRequests(lhr, allowed = ALLOWED_ORIGINS) {
  const items = lhr?.audits?.["network-requests"]?.details?.items ?? [];
  return items
    .map((item) => item.url)
    .filter((url) => typeof url === "string")
    .filter((url) => {
      let parsed;
      try {
        parsed = new URL(url);
      } catch {
        return true;
      }
      if (["data:", "blob:", "about:"].includes(parsed.protocol)) return false;
      return !allowed.includes(parsed.origin);
    });
}

/** Turns one Lighthouse result into a run result for the summary. */
export function runResult(run, lhr) {
  return {
    screen: run.screen,
    language: run.language,
    score: toScore(lhr?.categories?.accessibility?.score),
    failedAudits: failedAudits(lhr),
  };
}

export function formatRunLine({ screen, language, score }) {
  return `${screen} | ${language} | ${score}`;
}

export function formatMarkdownRow({ screen, language, score }) {
  return `| ${screen} | ${language} | ${score} |`;
}

export function formatFailure({ screen, language, score, failedAudits: audits }) {
  const names = audits.length ? audits.map((a) => `${a.id} (${a.title})`).join(", ") : "no failed audit reported";
  return `${screen} | ${language} | ${score}: ${names}`;
}

/**
 * Aggregates all completed runs. `ok` is true only when every expected run has an
 * integer score of at least MIN_SCORE.
 */
export function summarise(results, expectedRuns = SCREENS.length * LANGUAGES.length) {
  const lines = results.map(formatRunLine);
  const markdown = [
    "| Screen | Language | Score |",
    "| --- | --- | --- |",
    ...results.map(formatMarkdownRow),
  ];
  const failures = results.filter((r) => r.score === null || r.score < MIN_SCORE);
  const ok = results.length === expectedRuns && failures.length === 0;
  return { lines, markdown, failures, failureLines: failures.map(formatFailure), ok };
}
