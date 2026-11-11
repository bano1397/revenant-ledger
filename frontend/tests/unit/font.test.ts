import { existsSync, readFileSync, statSync } from "node:fs";
import { resolve } from "node:path";
import { describe, expect, it } from "vitest";

const fontsDir = resolve(__dirname, "../../public/fonts");
const fontPath = resolve(fontsDir, "NotoNastaliqUrdu-Variable.woff2");
const oflPath = resolve(fontsDir, "OFL.txt");

describe("self-hosted Noto Nastaliq Urdu font", () => {
  it("exists and is larger than 10 KB", () => {
    expect(existsSync(fontPath)).toBe(true);
    expect(statSync(fontPath).size).toBeGreaterThan(10 * 1024);
  });

  it("starts with the wOF2 magic bytes", () => {
    const magic = readFileSync(fontPath).subarray(0, 4).toString("ascii");
    expect(magic).toBe("wOF2");
  });

  it("ships the SIL Open Font License text", () => {
    expect(existsSync(oflPath)).toBe(true);
    expect(readFileSync(oflPath, "utf8")).toContain("SIL OPEN FONT LICENSE");
  });
});
