import { readFileSync, readdirSync, statSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";

const SRC = join(__dirname, "..", "..", "src");

function sourceFiles(dir: string): string[] {
  return readdirSync(dir).flatMap((name) => {
    const path = join(dir, name);
    if (statSync(path).isDirectory()) return sourceFiles(path);
    return /\.(ts|tsx)$/.test(name) ? [path] : [];
  });
}

/** Physical Tailwind utilities that do not mirror under dir="rtl" (after variant prefixes are removed). */
const PHYSICAL =
  /^-?(?:(?:m|p|scroll-m|scroll-p)[lr]-\S+|(?:left|right)-\S+|text-(?:left|right)|float-(?:left|right)|rounded-(?:[lr]|[tb][lr])(?:-\S+)?|border-[lr](?:-\S+)?)$/;

describe("logical utilities only", () => {
  it("uses no physical left/right Tailwind classes in src/", () => {
    const offenders: string[] = [];
    for (const file of sourceFiles(SRC)) {
      const text = readFileSync(file, "utf8");
      for (const m of text.matchAll(/"([^"\n]*)"|`([^`]*)`/g)) {
        for (const token of (m[1] ?? m[2] ?? "").split(/\s+/)) {
          const bare = token.replace(/^(?:[\w-]+:)+/, "");
          if (PHYSICAL.test(bare)) offenders.push(`${file}: ${token}`);
        }
      }
    }
    expect(offenders).toEqual([]);
  });
});
