import { spawnSync } from "node:child_process";
import { existsSync } from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";

// Vitest runs from `frontend/`; the contract check runs from the repository root with backend/.venv.
const repoRoot = path.resolve(process.cwd(), "..");
const python = path.join(repoRoot, "backend", ".venv", "bin", "python");
const script = path.join("frontend", "scripts", "check-fixture-contract.py");

describe("Mock_Backend contract check (Requirements 18.11, 20.23)", () => {
  it("validates the mock data and demo fixture against the real pydantic models", () => {
    expect(existsSync(python)).toBe(true);
    const result = spawnSync(python, [script], { cwd: repoRoot, encoding: "utf8", timeout: 60_000 });
    // Show the failing file and field in the assertion message.
    expect(result.status, `${result.stdout}\n${result.stderr}`).toBe(0);
    expect(result.stdout).toContain("Contract check passed");
  });
});
