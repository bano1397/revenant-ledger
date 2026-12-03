import { describe, expect, it } from "vitest";
import { customerPanelReducer, initialCustomerPanelState } from "../../src/lib/customerPanelState";
import {
  answerLanguageFor,
  buildConfirmAllBody,
  buildCreateBody,
  buildDraftBody,
  buildLinkBody,
  buildQueryRequest,
  buildRowPatch,
  confirmAllDisabled,
  countChars,
  eligibleCount,
  isOverMessageLimit,
  reminderLanguageFor,
  rowPatchFromInput,
} from "../../src/lib/requestBuilders";

describe("row patch", () => {
  it("sends only the edited field", () => {
    expect(buildRowPatch("item", "doodh")).toEqual({ item: "doodh" });
    expect(buildRowPatch("type", "jama")).toEqual({ type: "jama" });
  });

  it("refuses a non-integer amount", () => {
    expect(() => buildRowPatch("amount_paisa", 12.5)).toThrow(RangeError);
  });

  it("converts typed amounts to paisa and passes date text unchanged", () => {
    expect(rowPatchFromInput("amount_paisa", "1,500")).toEqual({ ok: true, patch: { amount_paisa: 150000 } });
    expect(rowPatchFromInput("amount_paisa", "1,5000")).toMatchObject({ ok: false, reason: "invalid" });
    expect(rowPatchFromInput("amount_paisa", "۱۵۰۰.۵")).toEqual({ ok: true, patch: { amount_paisa: 150050 } });
    expect(rowPatchFromInput("date", "۵ نومبر")).toEqual({ ok: true, patch: { date: "۵ نومبر" } });
    expect(rowPatchFromInput("date", "")).toMatchObject({ ok: false, reason: "empty" });
    expect(rowPatchFromInput("customer", " Ali ")).toEqual({ ok: true, patch: { customer: " Ali " } });
  });
});

describe("customer action bodies", () => {
  it("builds link and create bodies", () => {
    expect(buildLinkBody("c1", true)).toEqual({ action: "link", customer_id: "c1", save_alias: true });
    expect(buildCreateBody("  علی  ", false)).toEqual({ action: "create_new", name: "علی", save_alias: false });
    expect(buildCreateBody("   ", false)).toEqual({ error: "name" });
    expect(buildCreateBody("a".repeat(101), false)).toEqual({ error: "name" });
  });

  it("unticks remember-this-spelling after a request, even a failed one", () => {
    let s = customerPanelReducer(initialCustomerPanelState, { type: "set_save_alias", value: true });
    expect(s.saveAlias).toBe(true);
    s = customerPanelReducer(s, { type: "request_started" });
    expect(s).toEqual({ saveAlias: true, pending: true });
    s = customerPanelReducer(s, { type: "request_finished" });
    expect(s).toEqual({ saveAlias: false, pending: false });
  });
});

describe("confirm-all", () => {
  const rows = [{ eligible_for_confirm_all: true }, { eligible_for_confirm_all: false }, { eligible_for_confirm_all: true }];

  it("counts eligible rows and disables at zero", () => {
    expect(eligibleCount(rows)).toBe(2);
    expect(confirmAllDisabled(rows)).toBe(false);
    expect(confirmAllDisabled([{ eligible_for_confirm_all: false }])).toBe(true);
    expect(confirmAllDisabled([])).toBe(true);
  });

  it("sends an empty body unless acknowledged", () => {
    expect(buildConfirmAllBody(false)).toEqual({});
    expect(buildConfirmAllBody(true)).toEqual({ acknowledge_total_mismatch: true });
  });
});

describe("draft body and counter", () => {
  it("omits a blank shop name and always sends include_proof_note", () => {
    expect(buildDraftBody({ customerId: "c1", language: "urdu", shopName: "  ", includeProofNote: false })).toEqual({
      customer_id: "c1",
      language: "urdu",
      include_proof_note: false,
    });
    expect(buildDraftBody({ customerId: "c1", language: "roman_urdu", shopName: "Ali Store", includeProofNote: true })).toEqual({
      customer_id: "c1",
      language: "roman_urdu",
      shop_name: "Ali Store",
      include_proof_note: true,
    });
  });

  it("counts code points, not UTF-16 units", () => {
    expect(countChars("😀😀")).toBe(2);
    expect(countChars("علی")).toBe(3);
    expect(isOverMessageLimit("😀".repeat(1000))).toBe(false);
    expect(isOverMessageLimit("a".repeat(1001))).toBe(true);
  });
});

describe("question request and Language mappings", () => {
  it("trims the text and maps the Language", () => {
    expect(buildQueryRequest("  Ali ka kitna udhaar hai?  ", "roman")).toEqual({
      text: "Ali ka kitna udhaar hai?",
      answer_language: "roman_urdu",
    });
    expect(buildQueryRequest("علی", "ur", "c9")).toEqual({ text: "علی", answer_language: "urdu", customer_id: "c9" });
    expect(buildQueryRequest("   ", "en")).toEqual({ error: "QUERY_TEXT_INVALID" });
    expect(buildQueryRequest("x".repeat(501), "en")).toEqual({ error: "QUERY_TEXT_INVALID" });
  });

  it("maps Languages to answer and reminder languages", () => {
    expect(answerLanguageFor("en")).toBe("english");
    expect(reminderLanguageFor("ur")).toBe("urdu");
    expect(reminderLanguageFor("roman")).toBe("roman_urdu");
    expect(reminderLanguageFor("en")).toBeUndefined();
  });
});
