import { act, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { App } from "../../src/App";
import { Button } from "../../src/components/Button";
import { ErrorBoundary } from "../../src/components/ErrorBoundary";
import { OfflineBanner } from "../../src/components/OfflineBanner";
import { messages } from "../../src/i18n";
import { DemoProvider } from "../../src/state/DemoProvider";
import { LanguageProvider } from "../../src/state/LanguageProvider";
import { OnlineProvider, useOnline } from "../../src/state/OnlineProvider";

function openAt(path: string) {
  window.history.pushState({}, "", path);
  return render(<App />);
}

let online = true;

beforeEach(() => {
  online = true;
  Object.defineProperty(window.navigator, "onLine", { configurable: true, get: () => online });
  document.documentElement.removeAttribute("lang");
  document.documentElement.removeAttribute("dir");
});

afterEach(() => {
  window.history.pushState({}, "", "/");
  vi.restoreAllMocks();
});

describe("Language_Switch", () => {
  it("changes the text, lang and dir for each Language", async () => {
    const user = userEvent.setup();
    openAt("/customers");
    const group = screen.getByRole("group", { name: messages.en["lang.switch"] });

    await user.click(within(group).getByRole("button", { name: "اردو" }));
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent(messages.ur["shell.title.customers"]);
    expect(screen.getByRole("link", { name: messages.ur["nav.customers"] })).toBeInTheDocument();
    expect(document.documentElement).toHaveAttribute("lang", "ur");
    expect(document.documentElement).toHaveAttribute("dir", "rtl");
    expect(within(group).getByRole("button", { name: "اردو" })).toHaveAttribute("aria-pressed", "true");

    await user.click(within(group).getByRole("button", { name: "Roman Urdu" }));
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent(messages.roman["shell.title.customers"]);
    expect(document.documentElement).toHaveAttribute("lang", "ur-Latn");
    expect(document.documentElement).toHaveAttribute("dir", "ltr");

    await user.click(within(group).getByRole("button", { name: "English" }));
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent(messages.en["shell.title.customers"]);
    expect(document.documentElement).toHaveAttribute("lang", "en");
    expect(document.documentElement).toHaveAttribute("dir", "ltr");
  });
});

describe("BottomNav", () => {
  it("shows five items and marks only the current one", () => {
    openAt("/customers/c-1");
    const nav = screen.getByRole("navigation", { name: messages.en["shell.mainNav"] });
    const links = within(nav).getAllByRole("link");
    expect(links.map((l) => l.textContent)).toEqual(
      (["nav.scan", "nav.customers", "nav.reminders", "nav.ask", "nav.reports"] as const).map((k) => messages.en[k]),
    );
    const current = links.filter((l) => l.getAttribute("aria-current") === "page");
    expect(current.map((l) => l.textContent)).toEqual([messages.en["nav.customers"]]);
  });

  it("marks Scan as current on Page Review", () => {
    openAt("/pages/p-1");
    const nav = screen.getByRole("navigation", { name: messages.en["shell.mainNav"] });
    expect(within(nav).getByRole("link", { name: messages.en["nav.scan"] })).toHaveAttribute("aria-current", "page");
  });

  it("is a bottom bar only below 768 px", () => {
    openAt("/");
    const nav = screen.getByRole("navigation", { name: messages.en["shell.mainNav"] });
    expect(nav.className).toContain("fixed");
    expect(nav.className).toContain("bottom-0");
    expect(nav.className).toContain("md:static");
  });
});

function MutateProbe() {
  const { canMutate } = useOnline();
  return <Button icon="confirm" label="Confirm" disabled={!canMutate} />;
}

describe("offline banner", () => {
  it("appears and disables mutating buttons, then clears within 1 s", async () => {
    online = false;
    render(
      <LanguageProvider>
        <DemoProvider>
          <OnlineProvider>
            <OfflineBanner />
            <MutateProbe />
          </OnlineProvider>
        </DemoProvider>
      </LanguageProvider>,
    );
    expect(screen.getByRole("status")).toHaveTextContent(messages.en["shell.offline"]);
    expect(screen.getByRole("button", { name: "Confirm" })).toBeDisabled();

    online = true;
    act(() => {
      window.dispatchEvent(new Event("online"));
    });
    await waitFor(
      () => {
        expect(screen.queryByTestId("offline-banner")).not.toBeInTheDocument();
        expect(screen.getByRole("button", { name: "Confirm" })).toBeEnabled();
      },
      { timeout: 1000 },
    );
  });

  it("shows inside the app shell while offline", () => {
    online = false;
    openAt("/");
    expect(screen.getByTestId("offline-banner")).toHaveTextContent(messages.en["shell.offline"]);
  });
});

describe("routes", () => {
  it("shows not-found for an unknown route, with a button back to Scan", async () => {
    const user = userEvent.setup();
    openAt("/no-such-screen");
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent(messages.en["shell.notFound.title"]);
    await user.click(screen.getByRole("link", { name: messages.en["shell.notFound.goHome"] }));
    expect(window.location.pathname).toBe("/");
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent(messages.en["shell.title.capture"]);
  });

  it.each([
    ["/pages/p-1", "shell.title.review"],
    ["/customers/c-1", "shell.title.customer"],
    ["/reminders/r-1", "shell.title.reminder"],
    ["/privacy", "shell.title.privacy"],
  ] as const)("renders the screen on direct open of %s, with one h1", (path, key) => {
    openAt(path);
    const headings = screen.getAllByRole("heading", { level: 1 });
    expect(headings).toHaveLength(1);
    expect(headings[0]).toHaveTextContent(messages.en[key]);
  });

  it("has a skip link to the main region", () => {
    openAt("/");
    const skip = screen.getByRole("link", { name: messages.en["shell.skipToMain"] });
    expect(skip).toHaveAttribute("href", "#main");
    expect(screen.getByRole("main")).toHaveAttribute("id", "main");
  });
});

function Boom(): never {
  throw new Error("boom");
}

describe("ErrorBoundary", () => {
  it("shows the static panel in all three Languages", () => {
    // React itself reports caught errors in development; silence that noise here.
    vi.spyOn(console, "error").mockImplementation(() => undefined);
    render(
      <ErrorBoundary>
        <Boom />
      </ErrorBoundary>,
    );
    const panel = screen.getByRole("alert");
    for (const lang of ["en", "ur", "roman"] as const) {
      expect(panel).toHaveTextContent(messages[lang]["shell.crash.title"]);
      expect(panel).toHaveTextContent(messages[lang]["shell.crash.body"]);
    }
    expect(screen.getAllByRole("heading", { level: 1 })).toHaveLength(1);
  });
});
