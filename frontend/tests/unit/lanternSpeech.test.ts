import { describe, expect, it } from "vitest";
import type { Balance, QueryAnswer, Reminder } from "../../src/api/schemas";
import { fieldDisplay, fieldDisplayText } from "../../src/lib/fieldDisplay";
import { confirmGate, lanternState } from "../../src/lib/lantern";
import {
  answerSpeech,
  balanceSpeech,
  cardSpeech,
  cardSpeechParts,
  draftSpeech,
  spokenAmount,
} from "../../src/lib/speechText";
import { makeRow } from "../helpers/pageRow";

describe("lanternState", () => {
  it("glows for low, checks for medium, is quiet for high", () => {
    expect(lanternState({ confidence: "low", unclear: false }, false)).toEqual({
      level: "glow",
      reason: "low",
      canAcknowledge: true,
    });
    expect(lanternState({ confidence: "medium", unclear: false }, false).level).toBe("check");
    expect(lanternState({ confidence: "high", unclear: false }, false).level).toBe("none");
  });

  it("clears low after an acknowledgement but never clears unclear", () => {
    expect(lanternState({ confidence: "low", unclear: false }, true).level).toBe("none");
    expect(lanternState({ confidence: "high", unclear: true }, true)).toEqual({
      level: "glow",
      reason: "unclear",
      canAcknowledge: false,
    });
  });
});

describe("confirmGate", () => {
  it("blocks low and unclear fields, not medium, and drops acknowledged low fields", () => {
    const row = makeRow({
      date: { confidence: "medium" },
      amount_paisa: { confidence: "low" },
      type: { unclear: true, current: null },
    });
    expect(confirmGate(row, new Set())).toEqual({ blocking: ["amount_paisa", "type"], badgeCount: 2 });
    expect(confirmGate(row, new Set(["r1:amount_paisa", "r1:type"]))).toEqual({ blocking: ["type"], badgeCount: 1 });
    expect(confirmGate(row, new Set(["other:amount_paisa"])).badgeCount).toBe(2);
  });

  it("is zero for a clearly read row", () => {
    expect(confirmGate(makeRow(), new Set()).badgeCount).toBe(0);
  });
});

describe("fieldDisplay", () => {
  it("formats amount, date and type and keeps names verbatim", () => {
    const row = makeRow({ customer: { current: " Ali  Raza " } });
    expect(fieldDisplay(row.fields.amount_paisa, "amount_paisa", "en")).toEqual({ kind: "value", text: "Rs. 1,500.50" });
    expect(fieldDisplay(row.fields.date, "date", "ur")).toEqual({ kind: "value", text: "5 نومبر 2024" });
    expect(fieldDisplay(row.fields.type, "type", "roman")).toEqual({ kind: "value", text: "udhaar" });
    expect(fieldDisplay(row.fields.customer, "customer", "en")).toEqual({ kind: "value", text: " Ali  Raza " });
  });

  it("returns unclear even when a current value is present, and empty for a missing value", () => {
    const row = makeRow({ amount_paisa: { unclear: true, current: 999 }, item: { current: null } });
    const unclear = fieldDisplay(row.fields.amount_paisa, "amount_paisa", "en");
    expect(unclear).toEqual({ kind: "unclear" });
    expect(fieldDisplayText(unclear, "ur")).toBe("واضح نہیں");
    const empty = fieldDisplay(row.fields.item, "item", "en");
    expect(empty).toEqual({ kind: "empty" });
    expect(fieldDisplayText(empty, "en")).toBe("not available");
  });
});

describe("speechText", () => {
  it("speaks amounts from splitPaisa with paisa only when non-zero", () => {
    expect(spokenAmount(150_050, "en")).toBe("1500 rupees 50 paisa");
    expect(spokenAmount(150_000, "ur")).toBe("1500 روپے");
    expect(spokenAmount(5, "roman")).toBe("0 rupay 5 paisay");
    expect(spokenAmount(-250, "en")).toBe("minus 2 rupees 50 paisa");
  });

  it("speaks a card in order with the unclear word and lantern markers", () => {
    const row = makeRow({
      amount_paisa: { unclear: true, current: 777_00, ai: 777_00 },
      date: { confidence: "low" },
    });
    expect(cardSpeechParts(row, "en")).toEqual([
      "Line 1",
      "Date: 5 November 2024, check this",
      "Customer: Ali",
      "Item: doodh",
      "Amount: unclear",
      "Type: Credit given (udhaar)",
      "Status: not saved yet",
    ]);
    expect(cardSpeech(row, "en", new Set(["r1:date"])).text).toContain("Date: 5 November 2024. ");
    expect(cardSpeech(row, "en").text).not.toContain("777");
    expect(cardSpeech(row, "ur").lang).toBe("ur");
  });

  it("speaks balances as due, advance or nothing due", () => {
    const base: Balance = {
      customer_id: "c1",
      customer_name: "Ali",
      balance_paisa: 150_000,
      is_advance: false,
      days_overdue: 12,
      oldest_unpaid_date: "2024-11-05",
    };
    expect(balanceSpeech(base, "en").text).toBe(
      "Ali owes 1500 rupees. Oldest unpaid entry 5 November 2024, 12 days overdue",
    );
    expect(balanceSpeech({ ...base, balance_paisa: -5_000, oldest_unpaid_date: null }, "en").text).toBe(
      "Ali has paid 50 rupees in advance",
    );
    expect(balanceSpeech({ ...base, balance_paisa: 0, oldest_unpaid_date: null }, "roman").text).toBe(
      "Ali: kuch baqi nahin",
    );
  });

  it("speaks drafts and answers verbatim in their own Language", () => {
    expect(draftSpeech({ message_text: "Assalam o alaikum", language: "roman_urdu" } as Reminder)).toEqual({
      text: "Assalam o alaikum",
      lang: "roman",
    });
    expect(draftSpeech({ message_text: "السلام علیکم", language: "urdu" } as Reminder).lang).toBe("ur");
    expect(answerSpeech({ answer_text: "Ali owes Rs. 500", answer_language: "english" } as QueryAnswer)).toEqual({
      text: "Ali owes Rs. 500",
      lang: "en",
    });
  });
});
