import { describe, expect, it } from "vitest";
import type { Share } from "../../src/api/schemas";
import { translate } from "../../src/i18n";
import { filterByName, filterWindow } from "../../src/lib/filterWindow";
import { auditValueText, fmtNullable } from "../../src/lib/fmtNullable";
import { classifyShareError, decideShare } from "../../src/lib/shareDecision";
import { singleFlight } from "../../src/lib/singleFlight";

const cards = [{ customer_name: "Ali Raza" }, { customer_name: "Bilal" }, { customer_name: "ALIYA" }, { customer_name: "علی" }];

describe("filterByName and filterWindow", () => {
  it("matches a trimmed, case-insensitive substring in order", () => {
    expect(filterByName(cards, "  ali ").map((c) => c.customer_name)).toEqual(["Ali Raza", "ALIYA"]);
    expect(filterByName(cards, "علی")).toEqual([cards[3]]);
  });

  it("returns every card for an empty or blank query", () => {
    expect(filterByName(cards, "")).toEqual(cards);
    expect(filterByName(cards, "   ")).toEqual(cards);
  });

  it("flags no match and the show-more hint only when more customers exist", () => {
    expect(filterWindow(cards, "zz", 50, 120)).toMatchObject({ visible: [], noMatch: true, moreHint: true });
    expect(filterWindow(cards, "zz", 50, 4)).toMatchObject({ noMatch: true, moreHint: false });
    expect(filterWindow(cards, "", 2)).toMatchObject({ visible: cards.slice(0, 2), hasMore: true, next: 4 });
  });
});

const approved: Share = {
  share_link: "https://wa.me/920000000000?text=hi",
  share_text: "hi",
  proof_url: "/reminders/r1/proof",
  proof_filename: "proof.png",
  proof_content_type: "image/png",
};
const file = new File(["x"], "proof.png", { type: "image/png" });

describe("decideShare and classifyShareError", () => {
  it("uses Web Share only with a proof file the browser can share", () => {
    const env = { canShare: () => true, share: () => Promise.resolve() };
    expect(decideShare(approved, env, file)).toBe("web_share");
    expect(decideShare(approved, { ...env, canShare: () => false }, file)).toBe("wa_link");
    expect(decideShare(approved, env, null)).toBe("wa_link");
    expect(decideShare({ ...approved, proof_url: null }, env, file)).toBe("wa_link");
    expect(decideShare(approved, { share: env.share }, file)).toBe("wa_link");
    expect(decideShare(approved, {}, file)).toBe("wa_link");
  });

  it("treats AbortError as cancelled and everything else as failed", () => {
    expect(classifyShareError(new DOMException("x", "AbortError"))).toBe("cancelled");
    expect(classifyShareError(new DOMException("x", "NotAllowedError"))).toBe("failed");
    expect(classifyShareError(new TypeError("x"))).toBe("failed");
    expect(classifyShareError("AbortError")).toBe("failed");
    expect(classifyShareError(null)).toBe("failed");
  });
});

describe("fmtNullable and auditValueText", () => {
  it("shows the given 'not available' text for null and the formatted value otherwise", () => {
    expect(fmtNullable(null, String, "not available")).toBe("not available");
    expect(fmtNullable(undefined, String, "n/a")).toBe("n/a");
    expect(fmtNullable(0, String, "n/a")).toBe("0");
  });

  it("formats audit values per field and keeps null distinct from zero", () => {
    const na = translate("ur", "common.notAvailable");
    expect(auditValueText("difference_paisa", null, "ur", na)).toBe(na);
    expect(auditValueText("difference_paisa", 0, "en", "not available")).toBe("Rs. 0");
    expect(auditValueText("written_total_paisa", 150050, "en", "not available")).toBe("Rs. 1,500.50");
    expect(auditValueText("excluded_row_count", 3, "ur", na, { urduDigits: true })).toBe("۳");
    expect(auditValueText("last_jama_date", "2024-11-05", "en", "not available")).toBe("2024-11-05");
    expect(auditValueText("model_used", "gemini-2.5-flash", "en", "not available")).toBe("gemini-2.5-flash");
  });
});

describe("singleFlight", () => {
  it("runs once while pending and again after settling", async () => {
    let runs = 0;
    const action = singleFlight(async (x: number) => {
      runs += 1;
      return x * 2;
    });
    const a = action(1);
    const b = action(5);
    expect(a).toBe(b);
    expect(action.pending).toBe(true);
    expect(await a).toBe(2);
    expect(action.pending).toBe(false);
    expect(await action(5)).toBe(10);
    expect(runs).toBe(2);
  });

  it("releases after a rejection, including a synchronous throw", async () => {
    let runs = 0;
    const action = singleFlight((): Promise<void> => {
      runs += 1;
      throw new Error("boom");
    });
    await expect(action()).rejects.toThrow("boom");
    expect(action.pending).toBe(false);
    await expect(action()).rejects.toThrow("boom");
    expect(runs).toBe(2);
  });
});
