/**
 * Source guard tests: scan `frontend/src`, the fixtures, `package.json` and
 * `.env.example` as plain text, so the privacy and layering rules of the
 * design hold for every file, not only for the code paths other tests reach.
 * Requirements 1.8, 16.1, 16.2, 16.3, 16.4, 16.5, 16.6, 16.7, 16.8, 20.11.
 */
import { existsSync, readdirSync, readFileSync, statSync } from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";

// Vitest runs from `frontend/`.
const frontendRoot = process.cwd();
const repoRoot = path.resolve(frontendRoot, "..");
const srcRoot = path.join(frontendRoot, "src");

const TEXT_EXTENSIONS = new Set([".ts", ".tsx", ".js", ".jsx", ".mjs", ".css", ".json", ".html", ".svg"]);

interface SourceFile {
  /** Path relative to `frontend/`, with forward slashes. */
  rel: string;
  text: string;
}

function walk(dir: string): string[] {
  return readdirSync(dir).flatMap((name) => {
    const full = path.join(dir, name);
    return statSync(full).isDirectory() ? walk(full) : [full];
  });
}

function readTextFiles(dir: string): SourceFile[] {
  return walk(dir)
    .filter((f) => TEXT_EXTENSIONS.has(path.extname(f)))
    .map((f) => ({ rel: path.relative(frontendRoot, f).split(path.sep).join("/"), text: readFileSync(f, "utf8") }));
}

const isTest = (rel: string): boolean => /\.test\.[jt]sx?$/.test(rel);

/** Every text file in `src/`, tests included. */
const srcFiles = readTextFiles(srcRoot);
/** Files that ship in the bundle (co-located `*.test.ts` files do not). */
const shippedFiles = srcFiles.filter((f) => !isTest(f.rel));
const fixtureFiles = [
  ...readTextFiles(path.join(frontendRoot, "tests", "mock-backend")),
  ...srcFiles.filter((f) => f.rel.startsWith("src/demo/fixtures/")),
];

/** `file:line: text` for every line of `files` matching `pattern`. */
function hits(files: SourceFile[], pattern: RegExp, keep: (f: SourceFile, line: string) => boolean = () => true): string[] {
  const out: string[] = [];
  for (const f of files) {
    f.text.split("\n").forEach((line, i) => {
      if (pattern.test(line) && keep(f, line)) out.push(`${f.rel}:${i + 1}: ${line.trim().slice(0, 160)}`);
    });
  }
  return out;
}

describe("source guards", () => {
  it("finds the source tree", () => {
    expect(shippedFiles.length).toBeGreaterThan(50);
    expect(srcFiles.some((f) => f.rel === "src/api/fetchTransport.ts")).toBe(true);
    expect(srcFiles.some((f) => f.rel === "src/state/storage.ts")).toBe(true);
  });

  it("makes network calls only in src/api/fetchTransport.ts (Requirements 1.8, 16.2)", () => {
    const pattern = /\bfetch\s*\(|\bXMLHttpRequest\b|\bsendBeacon\b|\bWebSocket\b/;
    expect(hits(srcFiles, pattern, (f) => f.rel !== "src/api/fetchTransport.ts")).toEqual([]);
    const transport = srcFiles.find((f) => f.rel === "src/api/fetchTransport.ts");
    expect(transport?.text).toMatch(/\bfetch\s*\(/);
  });

  it("touches web storage only in src/state/storage.ts (Requirements 16.4, 16.5, 20.11)", () => {
    const pattern = /\b(localStorage|sessionStorage|indexedDB|caches|serviceWorker)\b/;
    expect(hits(srcFiles, pattern, (f) => f.rel !== "src/state/storage.ts")).toEqual([]);
  });

  it("stores only the three allowed keys (Requirement 16.4)", () => {
    const storage = srcFiles.find((f) => f.rel === "src/state/storage.ts");
    const text = storage?.text ?? "";
    // The only storage key literals are the three allowed ones.
    const keys = new Set(text.match(/["'`]gk\.[^"'`]*["'`]/g)?.map((k) => k.slice(1, -1)));
    expect([...keys].sort()).toEqual(["gk.lang", "gk.urduDigits", "gk.voiceNotice"]);
    // Only localStorage, and only through the read/write helpers with a key variable.
    expect(text).not.toMatch(/\b(sessionStorage|indexedDB|caches|serviceWorker)\b/);
    const calls = text.match(/localStorage\.\w+\([^)]*\)/g) ?? [];
    expect(calls.sort()).toEqual(["localStorage.getItem(key)", "localStorage.setItem(key, value)"]);
    // Every read/write call passes one of the STORAGE_KEYS constants.
    const helperCalls = text.match(/\b(read|write)\(([^,)]*)/g) ?? [];
    const args = helperCalls.map((c) => c.replace(/^(read|write)\(/, "").trim());
    for (const arg of args) {
      expect(["key: string", "STORAGE_KEYS.lang", "STORAGE_KEYS.urduDigits", "STORAGE_KEYS.voiceNotice"]).toContain(arg);
    }
  });

  it("never writes to console (Requirement 16.7)", () => {
    expect(hits(srcFiles, /\bconsole\./)).toEqual([]);
  });

  it("has no URL literal except the default API URL and the wa.me prefix (Requirements 16.2, 16.3)", () => {
    const url = /https?:\/\//;
    const allowed = (f: SourceFile, line: string): boolean => {
      if (f.rel === "src/config/env.ts" && /^export const DEFAULT_API_URL = "http:\/\/localhost:8000";$/.test(line.trim())) return true;
      if (f.rel === "src/demo/reminderText.ts" && /^export const WA_ME_PREFIX = "https:\/\/wa\.me\/";$/.test(line.trim())) return true;
      // The SVG XML namespace is an identifier inside an inline data-URI image; it is never fetched.
      if (f.rel === "src/components/ErrorArt.tsx" && line.replace(/xmlns="http:\/\/www\.w3\.org\/2000\/svg"/g, "").search(url) < 0) return true;
      // The demo fixture records the Backend `share_link` values, which always start with the wa.me prefix.
      if (f.rel.startsWith("src/demo/fixtures/") && line.replace(/https:\/\/wa\.me\//g, "").search(url) < 0) return true;
      return false;
    };
    expect(hits(shippedFiles, url, (f, line) => !allowed(f, line))).toEqual([]);
  });

  const pkg = JSON.parse(readFileSync(path.join(frontendRoot, "package.json"), "utf8")) as {
    dependencies?: Record<string, string>;
    devDependencies?: Record<string, string>;
  };
  const deps: Record<string, string> = { ...pkg.dependencies, ...pkg.devDependencies };

  it("lists no analytics, telemetry or error-reporting package (Requirement 16.1)", () => {
    const banned =
      /analytics|telemetry|tracking|tracker|gtag|google-tag|sentry|posthog|mixpanel|amplitude|segment|datadog|newrelic|new-relic|hotjar|fullstory|logrocket|bugsnag|rollbar|plausible|matomo|heap|clarity|opentelemetry|speed-insights|honeybadger|raygun|trackjs|smartlook|mouseflow|statsig|launchdarkly|optimizely/i;
    expect(Object.keys(deps).filter((name) => banned.test(name))).toEqual([]);
  });

  it("pins every dependency to an exact version", () => {
    const exact = /^\d+\.\d+\.\d+(-[0-9A-Za-z.-]+)?$/;
    expect(Object.entries(deps).filter(([, v]) => !exact.test(v))).toEqual([]);
  });

  it("contains no key-like string in src, fixtures or .env.example (Requirement 16.8)", () => {
    const keyLike = /AIza|(?<![\w-])sk-[A-Za-z0-9_-]|GEMINI_API_KEY/;
    // The demo fixture secret scanner and its tests must name the patterns they reject.
    const scanner = new Set(["src/demo/validateFixture.ts", "src/demo/validateFixture.test.ts"]);
    expect(hits([...srcFiles, ...fixtureFiles], keyLike, (f) => !scanner.has(f.rel))).toEqual([]);
    // Even the scanner files hold no real key: an `AIza` key is 39 characters, an `sk-` key 20 or more.
    const realKey = /AIza[0-9A-Za-z_-]{35}|(?<![\w-])sk-[A-Za-z0-9_-]{20,}/;
    expect(hits(srcFiles.filter((f) => scanner.has(f.rel)), realKey)).toEqual([]);

    for (const envPath of [path.join(repoRoot, ".env.example"), path.join(frontendRoot, ".env.example")]) {
      if (!existsSync(envPath)) continue;
      const lines = readFileSync(envPath, "utf8").split("\n");
      // `.env.example` lists variable names only: every assignment has an empty value or a non-secret default.
      const env: SourceFile = { rel: envPath, text: lines.join("\n") };
      expect(hits([env], /AIza|(?<![\w-])sk-[A-Za-z0-9_-]/)).toEqual([]);
      expect(hits([env], /^\s*GEMINI_API_KEY\s*=\s*\S/)).toEqual([]);
    }
  });

  it("revokes every Blob object URL in the module that creates it (Requirement 16.6)", () => {
    const creators = shippedFiles.filter((f) => /\bcreateObjectURL\b/.test(f.text));
    expect(creators.filter((f) => !/\brevokeObjectURL\b/.test(f.text)).map((f) => f.rel)).toEqual([]);
    // Each module revokes at least as often as it creates.
    for (const f of creators) {
      const created = f.text.match(/\bcreateObjectURL\b/g)?.length ?? 0;
      const revoked = f.text.match(/\brevokeObjectURL\b/g)?.length ?? 0;
      expect(revoked, f.rel).toBeGreaterThanOrEqual(created);
    }
  });
});
