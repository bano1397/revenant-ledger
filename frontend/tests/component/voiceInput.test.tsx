/**
 * Question Box voice input and Voice_Notice (Requirements 14.3 to 14.8,
 * 14.22, 6.6, 6.7, 16.9, 16.10). A fake recognizer stands in for the
 * browser's Web Speech API; the screen talks to the Mock_Backend.
 */
import { act, fireEvent, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { setTransportProvider } from "../../src/api/registry";
import { AppShell } from "../../src/components/AppShell";
import { apiBaseUrl } from "../../src/config/env";
import { AskPage } from "../../src/features/ask/AskPage";
import { messages, type Language } from "../../src/i18n";
import { DemoProvider } from "../../src/state/DemoProvider";
import { LanguageProvider } from "../../src/state/LanguageProvider";
import { NoticeProvider } from "../../src/state/NoticeProvider";
import { OnlineProvider } from "../../src/state/OnlineProvider";
import { STORAGE_KEYS } from "../../src/state/storage";
import { NO_SPEECH_TIMEOUT_MS, type Recognizer } from "../../src/state/useSpeechInput";
import { createMockTransport, type MockTransport } from "../mock-backend/transport";

class FakeRecognizer implements Recognizer {
  static instances: FakeRecognizer[] = [];
  lang = "";
  continuous = true;
  interimResults = true;
  maxAlternatives = 5;
  onresult: Recognizer["onresult"] = null;
  onerror: Recognizer["onerror"] = null;
  onend: Recognizer["onend"] = null;
  onspeechstart: Recognizer["onspeechstart"] = null;
  start = vi.fn();
  stop = vi.fn();
  abort = vi.fn();
  constructor() {
    FakeRecognizer.instances.push(this);
  }
}

type SpeechWindow = { SpeechRecognition?: unknown; webkitSpeechRecognition?: unknown };
const win = window as unknown as SpeechWindow;
let mock: MockTransport;

beforeEach(() => {
  FakeRecognizer.instances = [];
  win.SpeechRecognition = FakeRecognizer;
  mock = createMockTransport({ baseUrl: apiBaseUrl() });
  setTransportProvider(() => mock.transport);
});

afterEach(() => {
  vi.useRealTimers();
  delete win.SpeechRecognition;
  delete win.webkitSpeechRecognition;
  delete (window as unknown as { matchMedia?: unknown }).matchMedia;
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

const m = messages.en;
const mic = () => screen.getByRole("button", { name: m["ask.voice.start"] });
const field = () => screen.getByLabelText(m["ask.fieldLabel"]) as HTMLInputElement;
const dialog = () => screen.queryByRole("dialog");
const queryLog = () => mock.state.log.filter((r) => r.path === "/queries");
const storedKeys = () => Array.from({ length: localStorage.length }, (_, i) => localStorage.key(i)).sort();

function acceptAndListen(): FakeRecognizer {
  fireEvent.click(mic());
  fireEvent.click(screen.getByRole("button", { name: m["ask.voice.accept"] }));
  const rec = FakeRecognizer.instances.at(-1);
  if (!rec) throw new Error("no recognizer started");
  return rec;
}

describe("Voice_Notice", () => {
  it("shows the notice on the first press and starts nothing before acceptance", async () => {
    const user = userEvent.setup();
    openAsk();
    await user.click(mic());
    const d = dialog();
    expect(d).toHaveAttribute("aria-modal", "true");
    expect(d).toHaveAccessibleName(m["ask.voice.noticeTitle"]);
    expect(d).toHaveTextContent(m["ask.voice.noticeBody"]);
    expect(d?.contains(document.activeElement)).toBe(true);
    expect(FakeRecognizer.instances).toHaveLength(0);

    await user.click(screen.getByRole("button", { name: m["ask.voice.accept"] }));
    expect(dialog()).toBeNull();
    expect(FakeRecognizer.instances).toHaveLength(1);
    expect(FakeRecognizer.instances[0].start).toHaveBeenCalledTimes(1);
    expect(FakeRecognizer.instances[0].lang).toBe("en-US");
    expect(screen.getByRole("status")).toHaveTextContent(m["ask.voice.listening"]);
  });

  it("declining (button or Escape) starts nothing, stores nothing and returns focus", async () => {
    const user = userEvent.setup();
    openAsk();
    await user.type(field(), "Ali");
    await user.click(mic());
    await user.click(screen.getByRole("button", { name: m["ask.voice.decline"] }));
    expect(dialog()).toBeNull();
    expect(document.activeElement).toBe(mic());

    await user.click(mic());
    await user.keyboard("{Escape}");
    expect(dialog()).toBeNull();
    expect(FakeRecognizer.instances).toHaveLength(0);
    expect(localStorage.getItem(STORAGE_KEYS.voiceNotice)).toBeNull();
    expect(field()).toHaveValue("Ali");
    expect(field()).toBeEnabled();
  });

  it("stores acceptance only in gk.voiceNotice, skips the notice next time, and the link reopens it", async () => {
    const user = userEvent.setup();
    openAsk();
    const before = storedKeys();
    acceptAndListen();
    expect(localStorage.getItem(STORAGE_KEYS.voiceNotice)).toBe("1");
    expect(storedKeys()).toEqual([...before, STORAGE_KEYS.voiceNotice].sort());

    await user.click(screen.getByRole("button", { name: m["ask.voice.stop"] }));
    await user.click(mic());
    expect(dialog()).toBeNull();
    expect(FakeRecognizer.instances).toHaveLength(2);

    await user.click(screen.getByRole("button", { name: m["ask.voice.privacyLink"] }));
    expect(dialog()).not.toBeNull();
  });
});

describe("Speech_Input", () => {
  it("puts the transcript in the field and sends nothing until Ask", async () => {
    openAsk("roman");
    fireEvent.click(screen.getByRole("button", { name: messages.roman["ask.voice.start"] }));
    fireEvent.click(screen.getByRole("button", { name: messages.roman["ask.voice.accept"] }));
    const rec = FakeRecognizer.instances[0];
    expect(rec.lang).toBe("ur-PK");
    act(() => rec.onresult?.({ results: [[{ transcript: "Ali ka kitna udhaar hai" }]] }));
    act(() => rec.onend?.());
    const input = screen.getByLabelText(messages.roman["ask.fieldLabel"]);
    expect(input).toHaveValue("Ali ka kitna udhaar hai");
    expect(queryLog()).toHaveLength(0);
    expect(screen.queryByTestId("listening-ring")).toBeNull();
  });

  it("shows an animated ring while listening, static under Reduced_Motion", () => {
    const w = window as unknown as { matchMedia?: unknown };
    w.matchMedia = (query: string) => ({
      matches: query.includes("reduce"),
      media: query,
      addEventListener: () => {},
      removeEventListener: () => {},
    });
    openAsk();
    acceptAndListen();
    const ring = screen.getByTestId("listening-ring");
    expect(ring).toHaveAttribute("data-animated", "false");
    expect(ring.className).not.toContain("animate-");
  });

  it("animates the ring when Reduced_Motion is off", () => {
    openAsk();
    acceptAndListen();
    expect(screen.getByTestId("listening-ring")).toHaveAttribute("data-animated", "true");
  });

  it.each([
    ["not-allowed", "speech.inputDenied"],
    ["network", "speech.inputNetwork"],
  ] as const)("names the cause for %s and keeps the field", (code, key) => {
    openAsk();
    fireEvent.change(field(), { target: { value: "Kul" } });
    const rec = acceptAndListen();
    act(() => rec.onerror?.({ error: code }));
    expect(screen.getByRole("alert")).toHaveTextContent(m[key]);
    expect(screen.queryByTestId("listening-ring")).toBeNull();
    expect(mic()).toHaveAttribute("aria-pressed", "false");
    expect(field()).toHaveValue("Kul");
    expect(field()).toBeEnabled();
  });

  it("stops after 10 s of no speech and says so in Urdu", () => {
    vi.useFakeTimers();
    localStorage.setItem(STORAGE_KEYS.voiceNotice, "1");
    openAsk("ur");
    fireEvent.click(screen.getByRole("button", { name: messages.ur["ask.voice.start"] }));
    expect(FakeRecognizer.instances).toHaveLength(1);
    act(() => vi.advanceTimersByTime(NO_SPEECH_TIMEOUT_MS));
    expect(screen.getByRole("alert")).toHaveTextContent(messages.ur["speech.inputNoSpeech"]);
    expect(FakeRecognizer.instances[0].abort).toHaveBeenCalled();
    expect(screen.queryByTestId("listening-ring")).toBeNull();
  });

  it("hides the microphone and the voice link when the browser has no Speech_Input", () => {
    delete win.SpeechRecognition;
    openAsk();
    expect(screen.queryByRole("button", { name: m["ask.voice.start"] })).toBeNull();
    expect(screen.queryByRole("button", { name: m["ask.voice.privacyLink"] })).toBeNull();
    expect(field()).toBeEnabled();
  });
});
