/**
 * Ink_Lift_Animation controller, task 8.5 (Requirements 9.3 to 9.14, 5.13,
 * 5.15): plays once, Reduced_Motion, cancel on input, invalid boxes, no row
 * changes and replay, against the Mock_Backend transport.
 */
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, useLocation } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { setTransportProvider } from "../../src/api/registry";
import { AppRoutes } from "../../src/App";
import { AppShell } from "../../src/components/AppShell";
import { apiBaseUrl } from "../../src/config/env";
import { messages } from "../../src/i18n";
import { DemoProvider } from "../../src/state/DemoProvider";
import { LanguageProvider } from "../../src/state/LanguageProvider";
import { NoticeProvider } from "../../src/state/NoticeProvider";
import { OnlineProvider } from "../../src/state/OnlineProvider";
import { ids } from "../mock-backend/fixtures";
import { createMockTransport, type MockTransport } from "../mock-backend/transport";

const en = messages.en;
let mock: MockTransport;
let routerState: unknown = "unset";
const win = window as { matchMedia?: unknown };
const originalMatchMedia = win.matchMedia;

beforeEach(() => {
  mock = createMockTransport({ baseUrl: apiBaseUrl() });
  setTransportProvider(() => mock.transport);
  routerState = "unset";
});

afterEach(() => {
  expect(mock.unhandled).toEqual([]);
  setTransportProvider(null);
  win.matchMedia = originalMatchMedia;
  vi.restoreAllMocks();
});

function setReducedMotion(matches: boolean) {
  win.matchMedia = vi.fn(() => ({ matches, addEventListener: vi.fn(), removeEventListener: vi.fn() }));
}

function LocationProbe() {
  routerState = useLocation().state;
  return null;
}

function renderReview(state?: unknown) {
  return render(
    <LanguageProvider>
      <DemoProvider>
        <OnlineProvider>
          <NoticeProvider>
            <MemoryRouter initialEntries={[{ pathname: `/pages/${ids.page}`, state }]}>
              <LocationProbe />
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

const section = () => document.querySelector("section[data-page-id]") as HTMLElement;
const cards = () => screen.queryAllByRole("article");
const fading = () => cards().filter((c) => c.classList.contains("gk-card-in"));
const bands = () => [...document.querySelectorAll<HTMLElement>("[data-ink-band]")].map((b) => b.dataset.inkBand);
const clones = () => document.querySelectorAll("[data-ink-clone]");
const replay = () => screen.queryByRole("button", { name: en["review.inkReplay"] });

async function loaded() {
  await waitFor(() => expect(cards()).toHaveLength(4));
  await waitFor(() => expect(replay()).not.toBeNull());
}
async function playing() {
  await waitFor(() => expect(section()).toHaveAttribute("data-ink", "playing"));
}
async function atRest() {
  await waitFor(() => expect(section()).toHaveAttribute("data-ink", "idle"), { timeout: 2000 });
}

describe("Ink_Lift_Animation", () => {
  it("plays once from playInk, clears it, and keeps cards focusable from the first frame", async () => {
    renderReview({ playInk: true });
    await loaded();
    await playing();
    expect(section()).toHaveAttribute("data-ink-plays", "1");
    expect(fading()).toHaveLength(4);
    expect(bands()).toEqual([ids.rowClean, ids.rowLowAmount, ids.rowUnclear, ids.rowUnresolved]);
    expect(clones()).toHaveLength(4);
    // Decoration never takes input; cards stay real and operable.
    expect(document.querySelector("[data-ink-layer]")).toHaveClass("gk-decor");
    for (const card of cards()) {
      expect(card).not.toHaveAttribute("aria-hidden");
      expect(card).not.toHaveAttribute("inert");
      expect(card.style.visibility).toBe("");
    }
    const first = cards()[0] as HTMLElement;
    first.focus();
    expect(document.activeElement).toBe(first);
    await waitFor(() => expect(routerState).toEqual({}));

    await atRest();
    expect(fading()).toHaveLength(0);
    expect(bands()).toHaveLength(0);
    expect(clones()).toHaveLength(0);
    await new Promise((r) => setTimeout(r, 100));
    expect(section()).toHaveAttribute("data-ink-plays", "1");
  });

  it("is skipped under Reduced_Motion with cards at rest, and replay changes nothing", async () => {
    setReducedMotion(true);
    const user = userEvent.setup();
    renderReview({ playInk: true });
    await loaded();
    await waitFor(() => expect(routerState).toEqual({}));
    expect(section()).toHaveAttribute("data-ink", "idle");
    expect(section()).toHaveAttribute("data-ink-plays", "0");
    expect(fading()).toHaveLength(0);
    await user.click(replay() as HTMLElement);
    expect(section()).toHaveAttribute("data-ink", "idle");
    expect(section()).toHaveAttribute("data-ink-plays", "0");
    expect(fading()).toHaveLength(0);
    expect(bands()).toHaveLength(0);
  });

  it("cancels on pointer input within the same frame and the input still acts on its target", async () => {
    renderReview({ playInk: true });
    await loaded();
    await playing();
    const zoomIn = screen.getByRole("button", { name: en["review.zoomIn"] });
    const seen = vi.fn((e: Event) => e.defaultPrevented);
    zoomIn.addEventListener("pointerdown", seen);
    fireEvent.pointerDown(zoomIn);
    // Synchronous: no timer or frame has passed.
    expect(section()).toHaveAttribute("data-ink", "idle");
    expect(fading()).toHaveLength(0);
    expect(seen).toHaveBeenCalledTimes(1);
    expect(seen.mock.results[0]?.value).toBe(false);
    fireEvent.click(zoomIn);
    expect(screen.getByText("Zoom 200%")).toBeInTheDocument();
  });

  it("cancels on a key press within the same frame and the key still reaches its target", async () => {
    renderReview({ playInk: true });
    await loaded();
    await playing();
    const target = cards()[1] as HTMLElement;
    const seen = vi.fn((e: Event) => e.defaultPrevented);
    target.addEventListener("keydown", seen);
    fireEvent.keyDown(target, { key: "Tab" });
    expect(section()).toHaveAttribute("data-ink", "idle");
    expect(fading()).toHaveLength(0);
    expect(seen).toHaveBeenCalledTimes(1);
    expect(seen.mock.results[0]?.value).toBe(false);
  });

  it("gives a card without a lift to rows with an invalid or full-page box and lifts the rest", async () => {
    const rows = mock.state.page.rows;
    (rows[1] as (typeof rows)[number]).bbox = { x_min: 0.9, y_min: 0.22, x_max: 0.1, y_max: 0.3 };
    (rows[2] as (typeof rows)[number]).bbox = { x_min: 0, y_min: 0, x_max: 1, y_max: 1 };
    renderReview({ playInk: true });
    await loaded();
    await playing();
    expect(fading()).toHaveLength(4);
    expect(bands()).toEqual([ids.rowClean, ids.rowUnresolved]);
    expect(clones()).toHaveLength(2);
  });

  it("changes no row value, status or order and sends only GET requests", async () => {
    renderReview();
    await loaded();
    const before = cards().map((c) => [c.dataset.rowId, c.textContent]);
    await userEvent.setup().click(replay() as HTMLElement);
    await playing();
    expect(cards().map((c) => [c.dataset.rowId, c.textContent])).toEqual(before);
    await atRest();
    expect(cards().map((c) => [c.dataset.rowId, c.textContent])).toEqual(before);
    expect(mock.state.log.every((r) => r.method === "GET")).toBe(true);
  });

  it("shows cards at rest on an already read page, and replay plays once from the first row", async () => {
    const user = userEvent.setup();
    renderReview();
    await loaded();
    expect(section()).toHaveAttribute("data-ink", "idle");
    expect(section()).toHaveAttribute("data-ink-plays", "0");
    expect(fading()).toHaveLength(0);
    await user.click(replay() as HTMLElement);
    await playing();
    expect(section()).toHaveAttribute("data-ink-plays", "1");
    const delays = fading().map((c) => Number.parseInt(c.style.animationDelay, 10));
    expect(delays).toEqual([...delays].sort((a, b) => a - b));
    expect(bands()[0]).toBe(ids.rowClean);
    await atRest();
    expect(section()).toHaveAttribute("data-ink-plays", "1");
    expect(within(section()).getAllByRole("article")).toHaveLength(4);
  });
});
