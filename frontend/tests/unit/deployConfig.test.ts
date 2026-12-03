import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";
import { apiUrlBuildWarning } from "../../src/config/buildCheck";

// Vitest runs from `frontend/`.
const readJson = (path: string) => JSON.parse(readFileSync(path, "utf-8")) as Record<string, unknown>;

describe("production build warning for VITE_API_URL", () => {
  it("warns when the URL is empty and the build is not a demo", () => {
    for (const env of [{}, { VITE_API_URL: "" }, { VITE_API_URL: "  " }, { VITE_DEMO_MODE: "false" }, { VITE_DEMO_MODE: "TRUE" }]) {
      expect(apiUrlBuildWarning(env), JSON.stringify(env)).toMatch(/VITE_API_URL is empty/);
    }
  });

  it("stays quiet with a URL or a demo build", () => {
    expect(apiUrlBuildWarning({ VITE_API_URL: "https://api.example.com" })).toBeNull();
    expect(apiUrlBuildWarning({ VITE_DEMO_MODE: "true" })).toBeNull();
  });
});

describe("Vercel config", () => {
  it("rewrites every path to index.html so deep links load the app", () => {
    expect(readJson("vercel.json")).toEqual({ rewrites: [{ source: "/(.*)", destination: "/index.html" }] });
  });
});

describe("package.json", () => {
  it("pins the Node major version that CI reads", () => {
    const engines = readJson("package.json").engines as { node?: string } | undefined;
    expect(engines?.node).toMatch(/^\d+\.x$/);
  });
});
