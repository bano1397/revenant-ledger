import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { describe, expect, it } from "vitest";

// Requirements 1.7, 1.14, 16.3, 19.6, 20.15
const readme = readFileSync(resolve(__dirname, "../../README.md"), "utf8");

const SCREENS = ["Scan", "Page Review", "Customers", "Reminders", "Ask", "Reports", "Privacy"];
const LANGUAGES = ["Urdu", "English"];

function isIsoDate(text: string): boolean {
  const date = new Date(`${text}T00:00:00Z`);
  return !Number.isNaN(date.getTime()) && date.toISOString().slice(0, 10) === text;
}

/** The section that starts at `## <title>` and ends before the next `## ` heading. */
function section(title: string): string {
  const start = readme.indexOf(`## ${title}`);
  expect(start, `section "${title}"`).toBeGreaterThanOrEqual(0);
  const rest = readme.slice(start + 3);
  const end = rest.search(/^## /m);
  return end === -1 ? rest : rest.slice(0, end);
}

describe("frontend README", () => {
  it("records the Next.js-to-Vite deviation", () => {
    const text = section("Deviation from the workspace tech rule");
    expect(text).toContain("Next.js");
    expect(text).toMatch(/Vite/);
  });

  it("has a CSP example whose connect-src lists only the API base URL", () => {
    const policies = [...readme.matchAll(/connect-src ([^;"\n]+)/g)].map((m) => m[1]!.trim());
    expect(policies.length).toBeGreaterThan(0);
    for (const sources of policies) expect(sources.split(/\s+/)).toEqual(["https://api.example.com"]);
    expect(readme).toContain("Content-Security-Policy");
  });

  it("explains the SPA fallback with a Vercel rewrites example", () => {
    const text = section("SPA fallback on static hosts");
    expect(text).toContain("index.html");
    expect(text).toContain('"rewrites"');
  });

  it("documents Demo Mode and both fixture labels", () => {
    expect(readme).toContain("VITE_DEMO_MODE");
    expect(readme).toContain("Try with sample page");
    expect(readme).toContain("sample_data");
    expect(readme).toContain("live_gemini");
    expect(readme).toContain("backend/.venv/bin/python frontend/scripts/record-demo-fixture.py");
  });

  it("lists 14 Lighthouse scores, one per screen and language, with an ISO date", () => {
    const text = section("Lighthouse accessibility scores");
    const rows = [...text.matchAll(/^\| ([^|]+) \| ([^|]+) \| (\d{1,3}) \|$/gm)].map((m) => ({
      screen: m[1]!.trim(),
      language: m[2]!.trim(),
      score: Number(m[3]),
    }));
    expect(rows).toHaveLength(14);
    const keys = new Set(rows.map((r) => `${r.screen}|${r.language}`));
    for (const screen of SCREENS) for (const language of LANGUAGES) expect(keys).toContain(`${screen}|${language}`);
    for (const row of rows) expect(row.score).toBeGreaterThanOrEqual(90);
    expect(rows.every((r) => r.score <= 100)).toBe(true);

    const date = text.match(/\b(\d{4}-\d{2}-\d{2})\b/)?.[1];
    expect(date).toBeDefined();
    expect(isIsoDate(date!)).toBe(true);
  });

  it("contains no secret values", () => {
    expect(readme).not.toMatch(/AIza[0-9A-Za-z_-]{20,}/);
    expect(readme).not.toMatch(/GEMINI_API_KEY\s*=\s*\S/);
  });
});
