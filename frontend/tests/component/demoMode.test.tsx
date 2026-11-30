/**
 * Demo Mode wiring, task 15.6 (Requirements 20.1 to 20.14, 20.20 to 20.25,
 * 16.14). The live side is the Mock_Backend transport, so a test can prove
 * that Demo Mode sends it nothing and that "Exit demo" goes back to it.
 * `globalThis.fetch` is a spy that must never be called.
 */
import { act, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useLayoutEffect } from "react";
import { MemoryRouter, useLocation } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { currentTransport, setTransportProvider } from "../../src/api/registry";
import { App, AppRoutes } from "../../src/App";
import { AppShell } from "../../src/components/AppShell";
import { apiBaseUrl } from "../../src/config/env";
import { DEMO_ASSET_URLS } from "../../src/demo/assetUrls";
import rawFixture from "../../src/demo/fixtures/demo-fixture.json";
import { LANGUAGES, messages, type Language } from "../../src/i18n";
import { DemoProvider, useDemo, type DemoContextValue } from "../../src/state/DemoProvider";
import { LanguageProvider } from "../../src/state/LanguageProvider";
import { NoticeProvider } from "../../src/state/NoticeProvider";
import { OnlineProvider } from "../../src/state/OnlineProvider";
import { STORAGE_KEYS } from "../../src/state/storage";
import { createMockTransport, type MockTransport } from "../mock-backend/transport";

const en = messages.en;
const PAGE_ID = rawFixture.page.page_id;
const HAMZA = rawFixture.reminder_candidates.items[0]!.customer_id;
const FIRST_ROW = [...rawFixture.rows].sort((a, b) => a.line_number - b.line_number)[0]!.row_id;
const SIX_SCREENS = ["/", `/pages/${PAGE_ID}`, "/customers", "/reminders", "/ask", "/reports"] as const;
const BASE_TITLE = "Revenant Ledger";

let mock: MockTransport;
let fetchSpy: ReturnType<typeof vi.fn>;
let demo: DemoContextValue | null = null;
let pathname = "";
const win = window as { matchMedia?: unknown };
const originalMatchMedia = win.matchMedia;

beforeEach(() => {
  mock = createMockTransport({ baseUrl: apiBaseUrl() });
  setTransportProvider(() => mock.transport);
  fetchSpy = vi.fn((input: unknown) => {
    throw new Error(`Unhandled request: ${String(input)}`);
  });
  globalThis.fetch = fetchSpy as unknown as typeof fetch;
  document.title = BASE_TITLE;
  demo = null;
});

afterEach(() => {
  expect(mock.unhandled).toEqual([]);
  expect(fetchSpy).not.toHaveBeenCalled();
  setTransportProvider(null);
  win.matchMedia = originalMatchMedia;
  vi.unstubAllEnvs();
  vi.restoreAllMocks();
  window.history.pushState({}, "", "/");
});

function Probe() {
  demo = useDemo();
  pathname = useLocation().pathname;
  return null;
}

/** Starts Demo Mode before any screen effect runs (as pressing the sample button would). */
function AutoEnter() {
  const { enter } = useDemo();
  useLayoutEffect(() => {
    enter();
  }, [enter]);
  return null;
}

interface Options {
  path?: string;
  lang?: Language;
  fixture?: unknown;
  build?: boolean;
  autoEnter?: boolean;
}

function renderApp({ path = "/", lang = "en", fixture, build = false, autoEnter = false }: Options = {}) {
  localStorage.setItem(STORAGE_KEYS.lang, lang);
  return render(
    <LanguageProvider>
      <DemoProvider build={build} {...(fixture === undefined ? {} : { fixture })}>
        {autoEnter && <AutoEnter />}
        <OnlineProvider>
          <NoticeProvider>
            <MemoryRouter initialEntries={[path]}>
              <Probe />
              <AppShell>
                <AppRoutes />
              </AppShell>
            </MemoryRouter>
          </NoticeProvider>
        </OnlineProvider>
      </DemoProvider>
    </LanguageProvider>,
  );
}

const badge = () => screen.queryByTestId("demo-badge");
const sampleButton = (m = en) => screen.getByRole("button", { name: m["demo.trySample"] });
const exitButton = () => screen.queryByRole("button", { name: en["demo.exit"] });
const card = (rowId: string) =>
  screen.getAllByRole("article").find((c) => c.dataset.rowId === rowId) as HTMLElement;
const section = () => document.querySelector("section[data-page-id]") as HTMLElement;
const storageSnapshot = () => JSON.stringify(Object.entries({ ...localStorage }).sort());

function setReducedMotion(matches: boolean) {
  win.matchMedia = vi.fn(() => ({ matches, addEventListener: vi.fn(), removeEventListener: vi.fn() }));
}

async function enterFromCapture(user: ReturnType<typeof userEvent.setup>) {
  renderApp();
  // The capture screen asked the live Backend before Demo Mode; only later requests count.
  await waitFor(() => expect(mock.state.log).toHaveLength(1));
  mock.state.log.length = 0;
  await user.click(sampleButton());
  await waitFor(() => expect(screen.queryAllByRole("article").length).toBe(rawFixture.rows.length), { timeout: 1000 });
}

describe("Try with sample page", () => {
  it("is visible, with an icon and a 48 px target, when VITE_DEMO_MODE is unset", () => {
    vi.stubEnv("VITE_DEMO_MODE", "");
    window.history.pushState({}, "", "/");
    render(<App />);
    const button = sampleButton();
    expect(button.className).toMatch(/min-h-12/);
    expect(button.className).toMatch(/min-w-12/);
    expect(button.querySelector("svg")).not.toBeNull();
    expect(badge()).toBeNull();
  });

  it("is visible when VITE_DEMO_MODE is true, and the app starts in Demo Mode", async () => {
    vi.stubEnv("VITE_DEMO_MODE", "true");
    window.history.pushState({}, "", "/");
    render(<App />);
    expect(sampleButton()).toBeVisible();
    expect(badge()).not.toBeNull();
    // The demo build replaces "Exit demo" with its note; the badge stays.
    expect(exitButton()).toBeNull();
    expect(screen.getByTestId("demo-build-note")).toHaveTextContent(en["demo.buildNote"]);
    await act(async () => {
      await new Promise((r) => setTimeout(r, 50));
    });
    expect(mock.state.log).toEqual([]);
  });

  it("turns Demo Mode on and opens the sample page within 1000 ms, with the Ink_Lift", async () => {
    const user = userEvent.setup();
    renderApp();
    await waitFor(() => expect(mock.state.log).toHaveLength(1));
    mock.state.log.length = 0;
    const started = performance.now();
    await user.click(sampleButton());
    await waitFor(() => expect(pathname).toBe(`/pages/${PAGE_ID}`), { timeout: 1000 });
    expect(performance.now() - started).toBeLessThan(1000);
    expect(demo?.on).toBe(true);
    expect(badge()).not.toBeNull();
    await waitFor(() => expect(section()).toHaveAttribute("data-ink", "playing"), { timeout: 1000 });
    expect(section()).toHaveAttribute("data-ink-plays", "1");
    expect(mock.state.log).toEqual([]);
  });

  it("skips the Ink_Lift under Reduced_Motion", async () => {
    setReducedMotion(true);
    const user = userEvent.setup();
    await enterFromCapture(user);
    await act(async () => {
      await new Promise((r) => setTimeout(r, 100));
    });
    expect(section()).toHaveAttribute("data-ink", "idle");
    expect(section()).toHaveAttribute("data-ink-plays", "0");
  });
});

describe("VITE_DEMO_MODE", () => {
  for (const value of ["", "false", "True", "TRUE", "1", "true ", " true", "yes"]) {
    it(`starts with Demo Mode off for ${JSON.stringify(value)}`, async () => {
      vi.stubEnv("VITE_DEMO_MODE", value);
      window.history.pushState({}, "", "/");
      render(<App />);
      expect(badge()).toBeNull();
      expect(document.title).toBe(BASE_TITLE);
      // The capture screen asks the live Backend (here the Mock_Backend).
      await waitFor(() => expect(mock.state.log.map((r) => r.path)).toContain("/pages"));
    });
  }
});

// The bundled fixture may be a live_gemini recording or the sample_data fallback.
const LIVE = (rawFixture as { source: string }).source === "live_gemini";
const SRC_KEY = LIVE ? "demo.source.live" : "demo.source.sample";
const NOTE_KEY = LIVE ? "demo.note.live" : "demo.note.sample";

describe("Demo_Badge and chrome", () => {
  for (const lang of LANGUAGES) {
    const m = messages[lang];
    it(`shows the badge on each of the six screens in ${lang}, without a close control`, async () => {
      for (const path of SIX_SCREENS) {
        const view = renderApp({ path, lang, autoEnter: true });
        const b = await screen.findByTestId("demo-badge");
        expect(b).toHaveTextContent(m["demo.badge"]);
        expect(b).toHaveTextContent(m[SRC_KEY]);
        expect(b.querySelector("svg")).not.toBeNull();
        expect(within(b).queryAllByRole("button")).toEqual([]);
        expect(b.querySelector("a, [aria-label*='close' i]")).toBeNull();
        const exit = screen.getByRole("button", { name: m["demo.exit"] });
        expect(exit.className).toMatch(/min-h-12/);
        expect(exit.querySelector("svg")).not.toBeNull();
        expect(document.title).toBe(`${m["demo.titlePrefix"]} · ${BASE_TITLE}`);
        expect(screen.getAllByRole("heading", { level: 1 })).toHaveLength(1);
        await act(async () => {
          await new Promise((r) => setTimeout(r, 20));
        });
        view.unmount();
        expect(document.title).toBe(BASE_TITLE);
      }
      expect(mock.state.log).toEqual([]);
    });
  }

  it("shows the recorded-sample line on Review, Customers, Reminders and Ask only", async () => {
    for (const path of SIX_SCREENS) {
      const view = renderApp({ path, autoEnter: true });
      await screen.findByTestId("demo-badge");
      const note = document.querySelector("[data-demo-note]");
      const expected = path === "/" || path === "/reports" ? null : en[NOTE_KEY];
      if (expected === null) expect(note, path).toBeNull();
      else expect(note, path).toHaveTextContent(expected);
      view.unmount();
    }
  });

  it("a sample_data fixture says 'sample data' in all three Languages and never claims a live read", () => {
    for (const lang of LANGUAGES) {
      const m = messages[lang];
      expect(m["demo.source.sample"]).not.toMatch(/live|لائیو/i);
      expect(m["demo.note.sample"]).not.toMatch(/live|لائیو/i);
    }
    const sample = { ...structuredClone(rawFixture), source: "sample_data", source_label: "sample data", sample_origin: { recorded_output_file: "test_data/day1_results.json", recorded_output_key: "page3_english", fallback_reason: "READER_NOT_CONFIGURED" } };
    renderApp({ path: "/customers", fixture: sample, autoEnter: true });
    const text = `${badge()?.textContent} ${document.querySelector("[data-demo-note]")?.textContent}`;
    expect(text).toContain(en["demo.source.sample"]);
    expect(text).not.toMatch(/live/i);
  });

  it("only a live_gemini fixture says 'recorded from a live read'", () => {
    const { sample_origin: _origin, ...rest } = structuredClone(rawFixture) as typeof rawFixture & { sample_origin?: unknown };
    const live = { ...rest, source: "live_gemini", source_label: "live Gemini read" };
    renderApp({ path: "/customers", fixture: live, autoEnter: true });
    expect(badge()).toHaveTextContent(en["demo.source.live"]);
    expect(document.querySelector("[data-demo-note]")).toHaveTextContent(en["demo.note.live"]);
  });

  it("resolves demo images to bundled assets, never the API_Base_URL", async () => {
    const user = userEvent.setup();
    await enterFromCapture(user);
    const bundled = new Set(Object.values(DEMO_ASSET_URLS));
    const srcs = [...document.querySelectorAll("main img")].map((i) => i.getAttribute("src") ?? "");
    expect(srcs.some((s) => bundled.has(s))).toBe(true);
    for (const src of srcs) expect(src.startsWith(apiBaseUrl())).toBe(false);
  });
});

describe("Exit demo", () => {
  it("turns Demo Mode off, empties the Demo_Store and returns to / on the live Backend", async () => {
    const user = userEvent.setup();
    await enterFromCapture(user);
    expect(demo?.store).not.toBeNull();
    await user.click(within(card(FIRST_ROW)).getByRole("button", { name: en["review.reject"] }));
    await waitFor(() => expect(card(FIRST_ROW)).toHaveAttribute("data-status", "rejected"));

    await user.click(exitButton() as HTMLElement);
    await waitFor(() => expect(pathname).toBe("/"), { timeout: 1000 });
    expect(demo?.on).toBe(false);
    expect(demo?.store).toBeNull();
    expect(badge()).toBeNull();
    expect(exitButton()).toBeNull();
    expect(document.title).toBe(BASE_TITLE);
    expect(currentTransport()).toBe(mock.transport);
    await waitFor(() => expect(mock.state.log.map((r) => `${r.method} ${r.path}`)).toContain("GET /pages"));

    // The next start shows the recorded state, with 0 changes from before.
    await user.click(sampleButton());
    await waitFor(() => expect(screen.queryAllByRole("article").length).toBe(rawFixture.rows.length));
    expect(card(FIRST_ROW)).toHaveAttribute("data-status", "proposed");
  });
});

describe("changes stay in the Demo_Store", () => {
  it("an edit, a confirm and a reminder approve send 0 fetch calls and leave localStorage unchanged", async () => {
    const user = userEvent.setup();
    await enterFromCapture(user);
    const before = storageSnapshot();
    const row = () => card(FIRST_ROW);

    // Edit: the date (unclear only in fixtures recorded without a page year).
    await user.click(within(row()).getByRole("button", { name: "Edit: Date" }));
    const date = within(row()).getByLabelText(en["review.field.date"]);
    await user.clear(date);
    await user.type(date, "2025-11-10");
    await user.click(within(row()).getByRole("button", { name: "Save: Date" }));
    await waitFor(() => expect(row().querySelector('[data-editor="date"]')).toBeNull());

    // Link the customer, then confirm.
    const panel = () => row().querySelector("[data-customer-panel]") as HTMLElement;
    await user.click(panel().querySelector(`[data-candidate="${HAMZA}"]`) as HTMLElement);
    await waitFor(() => expect(panel()).toHaveAttribute("data-customer-panel", "linked"));
    await user.click(within(row()).getAllByRole("button", { name: en["review.confirm"] })[0]!);
    const step = row().querySelector("[data-ack-step]");
    if (step !== null) {
      for (const b of within(step as HTMLElement).queryAllByRole("button", { name: /This is right/ })) await user.click(b);
      await user.click(within(step as HTMLElement).getByRole("button", { name: en["review.confirm"] }));
    }
    await waitFor(() => expect(row()).toHaveAttribute("data-status", "confirmed"));

    // Reminder: draft and approve for Hamza.
    await user.click(screen.getAllByRole("link", { name: en["nav.reminders"] })[0]!);
    const candidate = await waitFor(() => {
      const el = document.querySelector<HTMLElement>(`[data-candidate="${HAMZA}"]`);
      if (el === null) throw new Error("no candidate card");
      return el;
    });
    await within(candidate).findByRole("button", { name: en["reminders.settings.save"] });
    await user.click(within(candidate).getByRole("button", { name: en["reminders.writeReminder"] }));
    await user.click(within(candidate).getByRole("radio", { name: en["reminders.form.langUrdu"] }));
    await user.click(within(candidate).getByRole("button", { name: en["reminders.form.write"] }));
    await user.click(await screen.findByRole("button", { name: en["reminders.draft.approve"] }));
    await screen.findByText(en["reminders.approved.status"]);

    expect(fetchSpy).not.toHaveBeenCalled();
    expect(mock.state.log).toEqual([]);
    expect(storageSnapshot()).toBe(before);
    const store = demo?.store?.getState();
    expect(store?.rows.find((r) => r.row_id === FIRST_ROW)?.status).toBe("confirmed");
    expect(store?.reminders.some((r) => r.status === "approved")).toBe(true);

    // "Send on WhatsApp": the in-app dialog only.
    const open = vi.spyOn(window, "open").mockReturnValue(null);
    const share = vi.fn(() => Promise.resolve());
    Object.defineProperty(navigator, "share", { configurable: true, value: share });
    Object.defineProperty(navigator, "canShare", { configurable: true, value: () => true });
    await user.click(screen.getByRole("button", { name: en["reminders.approved.send"] }));
    const dialog = await screen.findByRole("dialog");
    expect(dialog).toHaveTextContent(en["demo.share.nothingSent"]);
    expect(dialog.querySelector("[data-share-text]")?.textContent).not.toBe("");
    const proof = within(dialog).getByRole("img", { name: en["reminders.draft.proofAlt"] });
    expect(new Set(Object.values(DEMO_ASSET_URLS)).has(proof.getAttribute("src") ?? "")).toBe(true);
    expect(open).not.toHaveBeenCalled();
    expect(share).not.toHaveBeenCalled();
    expect(document.querySelectorAll('a[href*="wa.me"]')).toHaveLength(0);
    // The approved screen stays behind the dialog.
    expect(document.querySelector("[data-reminder-screen='approved']")).not.toBeNull();
    await user.click(within(dialog).getByRole("button", { name: en["action.close"] }));
    expect(screen.queryByRole("dialog")).toBeNull();
    delete (navigator as { share?: unknown }).share;
    delete (navigator as { canShare?: unknown }).canShare;
    expect(mock.state.log).toEqual([]);
  });
});

describe("invalid Demo_Fixture", () => {
  it("shows the sample-failed Error_Screen, keeps Demo Mode off and the photo buttons usable", async () => {
    const bad = structuredClone(rawFixture) as { rows: { fields: { amount_paisa: { current: number } } }[] };
    bad.rows[0]!.fields.amount_paisa.current = 1450.5;
    const user = userEvent.setup();
    renderApp({ fixture: bad });
    await user.click(sampleButton());
    expect(screen.getByRole("alert")).toHaveTextContent(en["demo.loadFailed"]);
    expect(pathname).toBe("/");
    expect(demo?.on).toBe(false);
    expect(demo?.store).toBeNull();
    expect(badge()).toBeNull();
    expect(currentTransport()).toBe(mock.transport);
    expect(screen.getByRole("button", { name: en["capture.takePhoto"] })).toBeEnabled();
    expect(screen.getByRole("button", { name: en["capture.chooseGallery"] })).toBeEnabled();
  });

  it("in a demo build, an invalid fixture also leaves Demo Mode off", () => {
    renderApp({ fixture: { source: "sample_data" }, build: true });
    expect(screen.getByRole("alert")).toHaveTextContent(en["demo.loadFailed"]);
    expect(badge()).toBeNull();
    expect(demo?.on).toBe(false);
  });
});
