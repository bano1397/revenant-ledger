import { describe, expect, it } from "vitest";
import {
  ANDROID_USER_AGENT,
  buildRunMatrix,
  chromeFlags,
  disallowedRequests,
  failedAudits,
  FIXTURE_PAGE_ID,
  formatMarkdownRow,
  formatRunLine,
  lighthouseFlags,
  runResult,
  summarise,
  toScore,
  type LhrLike,
  type RunResult,
} from "../../scripts/lighthouse-lib.mjs";
import { ids } from "../mock-backend/fixtures";
import { matchRoute } from "../../src/routes";

/** A Lighthouse-shaped result with the given audit scores (weight 1 unless listed in `unweighted`). */
function lhr(score: number | null, audits: Record<string, number | null>, unweighted: string[] = []): LhrLike {
  return {
    categories: {
      accessibility: {
        score,
        auditRefs: Object.keys(audits).map((id) => ({ id, weight: unweighted.includes(id) ? 0 : 1 })),
      },
    },
    audits: Object.fromEntries(
      Object.entries(audits).map(([id, s]) => [id, { id, title: `Title of ${id}`, score: s }]),
    ),
  };
}

const result = (screen: string, language: string, score: number | null, audits: string[] = []): RunResult => ({
  screen,
  language,
  score,
  failedAudits: audits.map((id) => ({ id, title: `Title of ${id}` })),
});

describe("run matrix", () => {
  const matrix = buildRunMatrix();

  it("has 14 entries: 7 routes times Urdu and English, each pair once", () => {
    expect(matrix).toHaveLength(14);
    const paths = ["/", `/pages/${FIXTURE_PAGE_ID}`, "/customers", "/reminders", "/ask", "/reports", "/privacy"];
    for (const language of ["Urdu", "English"]) {
      expect(matrix.filter((r) => r.language === language).map((r) => r.path)).toEqual(paths);
    }
    expect(new Set(matrix.map((r) => `${r.path}|${r.language}`)).size).toBe(14);
  });

  it("uses the Mock_Backend fixture page and only known app routes on the Frontend origin", () => {
    expect(FIXTURE_PAGE_ID).toBe(ids.page);
    for (const r of matrix) {
      expect(r.url).toBe(`http://localhost:3000${r.path}`);
      expect(matchRoute(r.path).name).not.toBe("notFound");
    }
  });

  it("passes --lang=ur-PK for Urdu and --lang=en-US for English", () => {
    expect(matrix.filter((r) => r.language === "Urdu").every((r) => r.chromeLang === "ur-PK" && r.docLang === "ur")).toBe(true);
    expect(matrix.filter((r) => r.language === "English").every((r) => r.chromeLang === "en-US" && r.docLang === "en")).toBe(true);
    expect(chromeFlags("ur-PK")).toContain("--lang=ur-PK");
    expect(chromeFlags("en-US")).toContain("--lang=en-US");
  });

  it("blocks host resolution for every host except localhost", () => {
    expect(chromeFlags("en-US")).toContain("--host-resolver-rules=MAP * ~NOTFOUND , EXCLUDE localhost");
  });

  it("measures accessibility only with a 360 by 640 Android mobile profile", () => {
    const flags = lighthouseFlags(9222);
    expect(flags.port).toBe(9222);
    expect(flags.onlyCategories).toEqual(["accessibility"]);
    expect(flags.formFactor).toBe("mobile");
    expect(flags.screenEmulation).toMatchObject({ mobile: true, width: 360, height: 640, disabled: false });
    expect(flags.emulatedUserAgent).toBe(ANDROID_USER_AGENT);
    expect(ANDROID_USER_AGENT).toContain("Android");
  });
});

describe("score formatting", () => {
  it("turns a 0..1 category score into an integer 0..100", () => {
    expect(toScore(0.934)).toBe(93);
    expect(toScore(0.895)).toBe(90);
    expect(toScore(1)).toBe(100);
    expect(toScore(0)).toBe(0);
  });

  it("returns null when there is no score", () => {
    expect(toScore(null)).toBeNull();
    expect(toScore(undefined)).toBeNull();
    expect(toScore(Number.NaN)).toBeNull();
  });

  it("prints `screen | language | score` and a Markdown row", () => {
    const r = result("Page Review", "Urdu", 96);
    expect(formatRunLine(r)).toBe("Page Review | Urdu | 96");
    expect(formatMarkdownRow(r)).toBe("| Page Review | Urdu | 96 |");
  });
});

describe("failure aggregation", () => {
  it("lists weighted audits that did not pass, skipping passed, unweighted and not-applicable ones", () => {
    const report = lhr(0.8, { "color-contrast": 0, label: 0.5, "image-alt": 1, "aria-roles": null, tabindex: 0 }, ["tabindex"]);
    expect(failedAudits(report)).toEqual([
      { id: "color-contrast", title: "Title of color-contrast" },
      { id: "label", title: "Title of label" },
    ]);
    expect(runResult({ screen: "Ask", language: "English" }, report)).toEqual({
      screen: "Ask",
      language: "English",
      score: 80,
      failedAudits: [
        { id: "color-contrast", title: "Title of color-contrast" },
        { id: "label", title: "Title of label" },
      ],
    });
  });

  it("is ok only when all 14 runs score 90 or higher", () => {
    const passing = buildRunMatrix().map((r) => result(r.screen, r.language, 90));
    const ok = summarise(passing);
    expect(ok.ok).toBe(true);
    expect(ok.lines).toHaveLength(14);
    expect(ok.markdown).toHaveLength(16);
    expect(ok.failureLines).toEqual([]);

    expect(summarise(passing.slice(0, 13)).ok).toBe(false);
  });

  it("collects every run below 90 with its screen, Language and failed audit names", () => {
    const runs = buildRunMatrix().map((r) => result(r.screen, r.language, 95));
    runs[2] = result("Customers", "Urdu", 89, ["color-contrast"]);
    runs[13] = result("Privacy", "English", 70, ["heading-order", "link-name"]);
    const summary = summarise(runs);
    expect(summary.ok).toBe(false);
    expect(summary.failures.map((f) => `${f.screen}|${f.language}`)).toEqual(["Customers|Urdu", "Privacy|English"]);
    expect(summary.failureLines).toEqual([
      "Customers | Urdu | 89: color-contrast (Title of color-contrast)",
      "Privacy | English | 70: heading-order (Title of heading-order), link-name (Title of link-name)",
    ]);
  });
});

describe("request host check", () => {
  const withRequests = (urls: string[]): LhrLike => ({
    audits: {
      "network-requests": { id: "network-requests", title: "Network Requests", score: null, details: { items: urls.map((url) => ({ url })) } },
    },
  });

  it("allows only the Frontend and Mock_Backend origins and local schemes", () => {
    const report = withRequests([
      "http://localhost:3000/assets/index.js",
      "http://localhost:8787/balances",
      "data:image/png;base64,AAAA",
      "blob:http://localhost:3000/abc",
      "https://fonts.googleapis.com/css",
      "http://localhost:9999/x",
    ]);
    expect(disallowedRequests(report)).toEqual(["https://fonts.googleapis.com/css", "http://localhost:9999/x"]);
  });
});
