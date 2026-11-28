import { spawnSync } from "node:child_process";
import { readFileSync } from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";
import rawFixture from "./fixtures/demo-fixture.json";
import { DEMO_ASSET_URLS } from "./assetUrls";
import {
  LIVE_LABEL,
  SAMPLE_LABEL,
  isIsoDate,
  stringValues,
  validateFixture,
  type DemoFixture,
} from "./validateFixture";

// Requirements 20.15, 20.17, 20.18, 20.19, 20.21, 20.23, 20.24.

// Vitest runs from `frontend/`.
const repoRoot = path.resolve(process.cwd(), "..");
const assetsDir = path.join(process.cwd(), "src", "demo", "assets");
const SAMPLE_PHOTO = path.join(repoRoot, "test_data", "page3_english.png");
const SAMPLE_KEY = "page3_english";
const PLACEHOLDER_PHONE = "0000000000"; // Requirement 20.21

const copy = (): Record<string, unknown> => structuredClone(rawFixture) as Record<string, unknown>;

function mustBeValid(): DemoFixture {
  const result = validateFixture(rawFixture);
  if (!result.ok) throw new Error(result.problems.join("\n"));
  return result.fixture;
}

/**
 * The Backend's stored form of a phone, computed by the real rule in
 * backend/app/reminders/phone.py (`normalise_phone`: strip a leading "00"
 * international prefix, then replace one leading "0" with the default
 * country code "92"). For "0000000000" that gives "92" + "0000000".
 */
function backendNormalisedPhone(raw: string): string {
  const python = path.join(repoRoot, "backend", ".venv", "bin", "python");
  const code = "import sys\nfrom app.reminders.phone import normalise_phone\nprint(normalise_phone(sys.argv[1]))";
  const result = spawnSync(python, ["-c", code, raw], {
    cwd: path.join(repoRoot, "backend"),
    encoding: "utf8",
  });
  if (result.status !== 0) throw new Error(result.stderr);
  return result.stdout.trim();
}

describe("Demo_Fixture validity (REQUIRED)", () => {
  it("passes validateFixture: zod schemas, safe paisa, 20.18 content, assets, no key, honest metadata", () => {
    expect(validateFixture(rawFixture)).toMatchObject({ ok: true });
  });

  it("has source live_gemini or sample_data with the matching label", () => {
    const fx = mustBeValid();
    expect(["live_gemini", "sample_data"]).toContain(fx.source);
    expect(fx.source_label).toBe(fx.source === "sample_data" ? SAMPLE_LABEL : LIVE_LABEL);
  });

  it("claims no live read anywhere when source is sample_data", () => {
    const fx = mustBeValid();
    if (fx.source !== "sample_data") return;
    const claims = stringValues(rawFixture).filter(([, text]) => /(^|[^a-z])live([^a-z]|$)/i.test(text));
    expect(claims).toEqual([]);
  });

  it("has ISO dates for recorded_on, recorded_at and reference_date", () => {
    const fx = mustBeValid();
    expect(isIsoDate(fx.recorded_on)).toBe(true);
    expect(isIsoDate(fx.recorded_at)).toBe(true);
    expect(isIsoDate(fx.reference_date)).toBe(true);
  });

  it("has an unresolved customer link (20.18)", () => {
    const { rows } = mustBeValid();
    expect(rows.some((r) => r.customer_link.link_status === "unresolved")).toBe(true);
  });

  it("references only asset files that exist in src/demo/assets", () => {
    const { assets } = mustBeValid();
    for (const name of [assets.page_photo, assets.proof, ...Object.values(assets.crops)]) {
      expect(DEMO_ASSET_URLS[name], name).toBeTypeOf("string");
      expect(readFileSync(path.join(assetsDir, name)).length).toBeGreaterThan(0);
    }
  });

  it("uses the fictional-names sample photo (20.19)", () => {
    const fx = mustBeValid();
    const photo = readFileSync(path.join(assetsDir, fx.assets.page_photo));
    expect(photo.equals(readFileSync(SAMPLE_PHOTO))).toBe(true);
    if (fx.source === "sample_data") expect(fx.sample_origin?.recorded_output_key).toBe(SAMPLE_KEY);
    // Every customer is a fictional name written on that sample page.
    const truth = JSON.parse(readFileSync(path.join(repoRoot, "test_data", "ground_truth.json"), "utf8"));
    const names = new Set<string>(truth[SAMPLE_KEY].rows.map((r: { customer: string }) => r.customer));
    for (const c of fx.customers) expect(names.has(c.name), c.name).toBe(true);
  });

  // User decision: "Accept the Backend's stored form". The recorder sends the
  // placeholder 0000000000 (Requirement 20.21); the real Backend stores it
  // normalised, so the fixture holds that form. Showing 0000000000 to the user
  // is the Demo_Adapter's job (task 15.5).
  it("stores only the Backend's normalised form of the placeholder phone", () => {
    const fx = mustBeValid();
    const stored = backendNormalisedPhone(PLACEHOLDER_PHONE);
    expect(stored).toBe("920000000");
    const settings = Object.values(fx.reminder_settings);
    expect(settings.length).toBeGreaterThan(0);
    for (const s of settings) expect(s.phone === null || s.phone === stored).toBe(true);
    // No other phone number: every wa.me number is the placeholder, and no
    // long digit run appears in any message or share text.
    const strings = stringValues(rawFixture);
    for (const [, text] of strings) {
      for (const m of text.matchAll(/wa\.me\/(\d+)/g)) expect(m[1]).toBe(stored);
    }
    const texts = strings.filter(([where]) => /(message_text|share_text|phone)$/.test(where));
    for (const [where, text] of texts) {
      const runs = (text.match(/\+?\d[\d\s-]{6,}\d/g) ?? []).filter((r) => r !== stored);
      expect(runs, where).toEqual([]);
    }
  });
});

describe("validateFixture rejects bad fixtures", () => {
  it("rejects a sample_data fixture with a live label", () => {
    const bad = copy();
    bad.source = "sample_data";
    bad.source_label = LIVE_LABEL;
    const result = validateFixture(bad);
    expect(result.ok).toBe(false);
    if (!result.ok) expect(result.problems.join("\n")).toMatch(/source_label|live read/);
  });

  it("rejects a sample_data fixture whose metadata claims a live read", () => {
    const bad = copy();
    bad.sample_origin = { note: "recorded from a live read" };
    expect(validateFixture(bad).ok).toBe(false);
  });

  it("rejects a float amount_paisa", () => {
    const bad = copy();
    const entries = bad.entries as { amount_paisa: number }[];
    entries[0].amount_paisa = 1450.5;
    const result = validateFixture(bad);
    expect(result.ok).toBe(false);
    if (!result.ok) expect(result.problems.join("\n")).toMatch(/entries\[0\]\.amount_paisa/);
  });

  it("rejects a float row amount_paisa", () => {
    const bad = copy();
    const rows = bad.rows as { fields: { amount_paisa: { current: number } } }[];
    rows[0].fields.amount_paisa.current = 0.5;
    expect(validateFixture(bad).ok).toBe(false);
  });

  it("rejects an unknown source and a non-ISO recorded_on", () => {
    const bad = copy();
    bad.source = "handmade";
    bad.recorded_on = "11/11/2026";
    const result = validateFixture(bad);
    expect(result.ok).toBe(false);
    if (!result.ok) expect(result.problems.join("\n")).toMatch(/recorded_on/);
  });

  it("rejects a missing asset", () => {
    const rest: Record<string, string> = { ...DEMO_ASSET_URLS };
    delete rest[mustBeValid().assets.proof];
    expect(validateFixture(rawFixture, rest).ok).toBe(false);
  });

  it("rejects an API key pattern", () => {
    const bad = copy();
    (bad.page as { warnings: string[] }).warnings = [`AIza${"x".repeat(35)}`];
    expect(validateFixture(bad).ok).toBe(false);
  });

  it("accepts a fixture with no low or unclear field when a link is unresolved (20.18)", () => {
    const good = copy();
    for (const key of ["rows", "page"] as const) {
      const rows = (key === "rows" ? good.rows : (good.page as { rows: unknown[] }).rows) as {
        fields: Record<string, { confidence: string; unclear: boolean }>;
      }[];
      for (const r of rows) {
        for (const f of Object.values(r.fields)) {
          if (f.confidence === "low") f.confidence = "medium";
          f.unclear = false;
        }
      }
    }
    expect(validateFixture(good)).toMatchObject({ ok: true });
  });

  it("rejects a fixture without an unresolved customer link (20.18)", () => {
    const bad = copy();
    for (const key of ["rows", "page"] as const) {
      const rows = (key === "rows" ? bad.rows : (bad.page as { rows: unknown[] }).rows) as {
        customer_link: { link_status: string };
      }[];
      for (const r of rows) r.customer_link.link_status = "shopkeeper";
    }
    const result = validateFixture(bad);
    expect(result.ok).toBe(false);
    if (!result.ok) expect(result.problems.join("\n")).toMatch(/unresolved/);
  });
});
