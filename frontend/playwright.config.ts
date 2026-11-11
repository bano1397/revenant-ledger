import { defineConfig, devices } from "@playwright/test";

/**
 * One project, one spec (Requirement 18.9). The servers are started and
 * stopped by `scripts/e2e.mjs`, so there is no `webServer` block here.
 * Reports go only to `test-results/` (Requirement 18.15).
 */
export default defineConfig({
  testDir: "./e2e",
  outputDir: "./test-results",
  fullyParallel: false,
  workers: 1,
  retries: 0,
  forbidOnly: true,
  reporter: [["list"]],
  timeout: 120_000,
  expect: { timeout: 10_000 },
  use: {
    baseURL: "http://localhost:3000",
    locale: "en-US",
    reducedMotion: "no-preference",
    trace: "off",
    screenshot: "off",
    video: "off",
  },
  projects: [{ name: "chromium", use: { ...devices["Desktop Chrome"], reducedMotion: "no-preference" } }],
});
