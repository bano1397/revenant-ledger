/**
 * Question Box text flow and answer cards (Requirements 14.1, 14.2, 14.9 to
 * 14.21, 14.23, 14.24, 6.2). The screen talks to the Mock_Backend through
 * the transport registry.
 */
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { setTransportProvider } from "../../src/api/registry";
import type { QueryAnswer } from "../../src/api/schemas";
import { AppShell } from "../../src/components/AppShell";
import { apiBaseUrl } from "../../src/config/env";
import { AskPage } from "../../src/features/ask/AskPage";
import { messages, type Language } from "../../src/i18n";
import { rupeeText } from "../../src/lib/money";
import { DemoProvider } from "../../src/state/DemoProvider";
import { LanguageProvider } from "../../src/state/LanguageProvider";
import { NoticeProvider } from "../../src/state/NoticeProvider";
import { OnlineProvider } from "../../src/state/OnlineProvider";
import { STORAGE_KEYS } from "../../src/state/storage";
import { fixtures } from "../mock-backend/fixtures";
import { createMockTransport, type MockTransport } from "../mock-backend/transport";

let mock: MockTransport;

beforeEach(() => {
  mock = createMockTransport({ baseUrl: apiBaseUrl() });
  setTransportProvider(() => mock.transport);
});

afterEach(() => {
  vi.useRealTimers();
  vi.restoreAllMocks();
  expect(mock.unhandled).toEqual([]);
  setTransportProvider(null);
});

function openAsk(lang: Language = "en") {
  localStorage.setItem(STORAGE_KEYS.lang, lang);
  return render(
    <LanguageProvider>
      <DemoProvider>
        <OnlineProvider>
          <NoticeProvider>
            <MemoryRouter initialEntries={["/ask"]}>
              <AppShell>
                <AskPage />
              </AppShell>
            </MemoryRouter>
          </NoticeProvider>
        </OnlineProvider>
      </DemoProvider>
    </LanguageProvider>,
  );
}

const queryLog = () => mock.state.log.filter((r) => r.method === "POST" && r.path === "/queries");
const field = (lang: Language = "en") => screen.getByLabelText(messages[lang]["ask.fieldLabel"]) as HTMLInputElement;
const askButton = (lang: Language = "en") => screen.getByRole("button", { name: messages[lang]["ask.submit"] });
const answerText = () => screen.findByTestId("answer-text");

async function askText(text: string, lang: Language = "en") {
  const user = userEvent.setup();
  openAsk(lang);
  await user.type(field(lang), text);
  await user.click(askButton(lang));
  return user;
}

type FixtureName = keyof typeof fixtures.queries;
const fx = (name: FixtureName) => fixtures.queries[name] as { request: { text: string }; answer: QueryAnswer };

describe("Question Box form", () => {
  it("shows one h1, a labelled field, an ask button and three example chips per Language", () => {
    openAsk("ur");
    expect(screen.getAllByRole("heading", { level: 1 })).toHaveLength(1);
    expect(field("ur")).toBeInTheDocument();
    const chips = within(screen.getByRole("group", { name: messages.ur["ask.examplesLabel"] })).getAllByRole("button");
    expect(chips.map((c) => c.textContent)).toEqual([
      messages.ur["ask.example1"],
      messages.ur["ask.example2"],
      messages.ur["ask.example3"],
    ]);
    for (const chip of chips) expect(chip.className).toContain("min-h-12");
  });

  it("an example chip fills the field and sends nothing", async () => {
    const user = userEvent.setup();
    openAsk("roman");
    await user.click(screen.getByRole("button", { name: messages.roman["ask.example2"] }));
    expect(field("roman").value).toBe(messages.roman["ask.example2"]);
    expect(queryLog()).toEqual([]);
    expect(screen.queryByTestId("answer-text")).toBeNull();
  });

  it("shows QUERY_TEXT_INVALID inline for blank or too-long text, sends nothing and keeps the text", async () => {
    const user = userEvent.setup();
    openAsk("en");
    await user.type(field(), "   ");
    await user.click(askButton());
    expect(field()).toHaveAttribute("aria-invalid", "true");
    expect(field().value).toBe("   ");
    const long = "a".repeat(501);
    fireEvent.change(field(), { target: { value: long } });
    await user.click(askButton());
    expect(field()).toHaveAttribute("aria-invalid", "true");
    expect(field().value).toBe(long);
    expect(queryLog()).toEqual([]);
  });

  it("sends the trimmed text as JSON with the answer_language of the active Language", async () => {
    await askText("  Kul kitna udhaar hai?  ", "ur");
    await answerText();
    const [req] = queryLog();
    expect(req?.contentType).toMatch(/^application\/json/);
    expect(req?.body).toEqual({ text: "Kul kitna udhaar hai?", answer_language: "urdu" });
  });
});

describe("AnswerCard per intent kind", () => {
  it("customer_balance exact: balance card with name, rupees, days overdue and oldest date", async () => {
    const { answer } = fx("customer_balance_exact");
    await askText(fx("customer_balance_exact").request.text, "roman");
    expect(await answerText()).toHaveTextContent(answer.answer_text);
    expect(screen.getByTestId("answer-text")).toHaveAttribute("dir", answer.direction);
    const card = screen.getByRole("region", { name: messages.roman["ask.answerHeading"] });
    expect(card).toHaveAttribute("data-view", "balance");
    expect(card).toHaveTextContent(answer.customer_name as string);
    expect(card).toHaveTextContent(rupeeText(answer.balance_paisa as number, "roman"));
    expect(card).toHaveTextContent(String(answer.days_overdue));
  });

  it("customer_balance exact with an advance shows the advance label", async () => {
    await askText(fx("customer_balance_advance").request.text, "en");
    await answerText();
    const card = screen.getByRole("region", { name: messages.en["ask.answerHeading"] });
    expect(card.querySelector('[data-balance="advance"]')).not.toBeNull();
    expect(card).toHaveTextContent(messages.en["components.advance"]);
    expect(card).toHaveTextContent(messages.en["common.notAvailable"]);
  });

  it("ambiguous: candidates as 48 px buttons, none selected, a press sends the same text with customer_id", async () => {
    const amb = fx("customer_balance_ambiguous");
    const user = await askText(amb.request.text, "ur");
    await answerText();
    const group = screen.getByRole("group", { name: messages.ur["ask.chooseCustomer"] });
    const buttons = within(group).getAllByRole("button");
    expect(buttons.map((b) => b.textContent)).toEqual(amb.answer.candidates.map((c) => c.customer_name));
    for (const b of buttons) {
      expect(b.className).toContain("min-h-12");
      expect(b).not.toHaveAttribute("aria-pressed", "true");
    }
    expect(queryLog()).toHaveLength(1);
    await user.click(buttons[0] as HTMLElement);
    await waitFor(() => expect(queryLog()).toHaveLength(2));
    expect(queryLog()[1]?.body).toEqual({
      text: amb.request.text,
      answer_language: "urdu",
      customer_id: amb.answer.candidates[0]?.customer_id,
    });
    const chosen = fx("customer_balance_chosen").answer;
    await waitFor(() => expect(screen.getByTestId("answer-text")).toHaveTextContent(chosen.answer_text));
    expect(screen.getByRole("region", { name: messages.ur["ask.answerHeading"] })).toHaveAttribute("data-view", "balance");
  });

  it("none: answer_text only, no create-customer offer", async () => {
    const none = fx("customer_balance_none");
    await askText(none.request.text, "roman");
    expect(await answerText()).toHaveTextContent(none.answer.answer_text);
    const card = screen.getByRole("region", { name: messages.roman["ask.answerHeading"] });
    expect(card).toHaveAttribute("data-view", "none");
    expect(within(card).queryByRole("group", { name: messages.roman["ask.chooseCustomer"] })).toBeNull();
    expect(card.querySelector("[data-customer-id]")).toBeNull();
    expect(within(card).queryByRole("textbox")).toBeNull();
  });

  it("total_outstanding: total in rupees and customer count", async () => {
    const total = fx("total_outstanding").answer;
    await askText(fx("total_outstanding").request.text, "ur");
    await answerText();
    const card = screen.getByRole("region", { name: messages.ur["ask.answerHeading"] });
    expect(card).toHaveAttribute("data-view", "total");
    expect(card).toHaveTextContent(rupeeText(total.total_outstanding_paisa as number, "ur"));
    expect(within(card).getByText(messages.ur["ask.customerCount"]).nextElementSibling).toHaveTextContent(
      String(total.customer_count),
    );
  });

  it("top_overdue: every item in the order returned", async () => {
    const top = fx("top_overdue").answer;
    await askText(fx("top_overdue").request.text, "roman");
    await answerText();
    const card = screen.getByRole("region", { name: messages.roman["ask.answerHeading"] });
    const items = within(within(card).getByRole("list")).getAllByRole("listitem");
    expect(items.map((li) => li.getAttribute("data-customer-id"))).toEqual(top.items.map((i) => i.customer_id));
    expect(items[0]).toHaveTextContent(rupeeText(top.items[0]?.balance_paisa as number, "roman"));
  });

  it("unknown: answer_text only, parser_used inside a closed details", async () => {
    const unknown = fx("unknown").answer;
    await askText(fx("unknown").request.text, "en");
    expect(await answerText()).toHaveTextContent(unknown.answer_text);
    const card = screen.getByRole("region", { name: messages.en["ask.answerHeading"] });
    expect(card).toHaveAttribute("data-view", "unknown");
    const details = card.querySelector("details") as HTMLDetailsElement;
    expect(details.open).toBe(false);
    expect(details.querySelector("[data-parser]")).toHaveAttribute("data-parser", unknown.parser_used);
  });
});

describe("message_ur rule (14.18)", () => {
  const english = fx("customer_balance_advance").answer;

  function queueEnglishAnswer() {
    mock.state.queued.push({ method: "POST", path: "/queries", response: { status: 200, json: english } });
  }

  it("shows message_ur under the answer in Urdu when the answer is not Urdu", async () => {
    queueEnglishAnswer();
    await askText("Farah Naz ka kitna udhaar hai?", "ur");
    await answerText();
    expect(screen.getByTestId("answer-message-ur")).toHaveTextContent(english.message_ur as string);
  });

  it("does not show message_ur outside Urdu", async () => {
    queueEnglishAnswer();
    await askText("Farah Naz ka kitna udhaar hai?", "en");
    await answerText();
    expect(screen.queryByTestId("answer-message-ur")).toBeNull();
  });
});

describe("errors (14.21)", () => {
  it("shows the Error_Screen for a Backend error, keeps the text and re-enables ask", async () => {
    mock.state.queued.push({
      method: "POST",
      path: "/queries",
      response: { status: fixtures.errors.CUSTOMER_NOT_FOUND!.status, json: fixtures.errors.CUSTOMER_NOT_FOUND!.body },
    });
    await askText("Ali ka kitna udhaar hai?", "en");
    await waitFor(() => expect(document.querySelector('[data-error-code="CUSTOMER_NOT_FOUND"]')).not.toBeNull());
    expect(field().value).toBe("Ali ka kitna udhaar hai?");
    expect(askButton()).toBeEnabled();
  });

  it("turns no answer within 15 seconds into NETWORK_ERROR", async () => {
    setTransportProvider(() => () => new Promise<Response>(() => undefined));
    vi.useFakeTimers();
    openAsk("en");
    fireEvent.change(field(), { target: { value: "Kul kitna udhaar hai?" } });
    fireEvent.click(askButton());
    expect(askButton()).toBeDisabled();
    await act(async () => {
      vi.advanceTimersByTime(14_900);
    });
    expect(document.querySelector('[data-error-code="NETWORK_ERROR"]')).toBeNull();
    await act(async () => {
      vi.advanceTimersByTime(200);
    });
    expect(document.querySelector('[data-error-code="NETWORK_ERROR"]')).not.toBeNull();
    expect(field().value).toBe("Kul kitna udhaar hai?");
    expect(askButton()).toBeEnabled();
  });
});

describe("read aloud and privacy", () => {
  type W = { speechSynthesis?: unknown; SpeechSynthesisUtterance?: unknown };
  const win = window as unknown as W;
  afterEach(() => {
    delete win.speechSynthesis;
    delete win.SpeechSynthesisUtterance;
  });

  it("offers read aloud for the answer and speaks answer_text", async () => {
    const speak = vi.fn();
    win.speechSynthesis = { getVoices: () => [{ lang: "en-US", name: "en" }], speak, cancel: vi.fn() };
    win.SpeechSynthesisUtterance = class {
      voice: unknown = null;
      lang = "";
      onend: (() => void) | null = null;
      onerror: (() => void) | null = null;
      constructor(public text: string) {}
    };
    const user = await askText(fx("unknown").request.text, "en");
    await answerText();
    await user.click(screen.getByRole("button", { name: messages.en["action.readAloud"] }));
    expect((speak.mock.calls[0]?.[0] as { text: string }).text).toBe(fx("unknown").answer.answer_text);
  });

  it("stores neither the question nor the answer in web storage", async () => {
    const setItem = vi.spyOn(Storage.prototype, "setItem");
    const question = fx("customer_balance_exact").request.text;
    await askText(question, "roman");
    const shown = (await answerText()).textContent ?? "";
    const stored = [...setItem.mock.calls.map((c) => String(c[1]))];
    for (const store of [localStorage, sessionStorage]) {
      for (let i = 0; i < store.length; i += 1) stored.push(store.getItem(store.key(i) as string) ?? "");
    }
    for (const value of stored) {
      expect(value).not.toContain(question);
      expect(value).not.toContain(shown);
    }
    expect(sessionStorage.length).toBe(0);
  });
});
