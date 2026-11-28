import { spawnSync } from "node:child_process";
import { existsSync } from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";

// Vitest runs from `frontend/`; the recorder runs from the repository root with backend/.venv.
const repoRoot = path.resolve(process.cwd(), "..");
const python = path.join(repoRoot, "backend", ".venv", "bin", "python");
const script = path.join("frontend", "scripts", "record-demo-fixture.py");

describe("Fixture_Recorder", () => {
  it("prints --help with backend/.venv and exits 0", () => {
    expect(existsSync(python)).toBe(true);
    const result = spawnSync(python, [script, "--help"], { cwd: repoRoot, encoding: "utf8" });
    expect(result.status).toBe(0);
    expect(result.stdout).toContain("--yes-fictional");
    expect(result.stdout).toContain("--dry-check");
    expect(result.stdout).toContain("--live-only");
  });
});
