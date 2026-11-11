/**
 * Accessibility checks, task 17.2 (Requirements 5.6, 5.7, 5.8, 5.10, 5.11,
 * 18.8): the six screens in each of the three Languages (18 checks) render
 * against the Mock_Backend transport and axe reports no violation of impact
 * `serious` or `critical`.
 */
import { render, screen, waitFor, within } from "@testing-library/react";
import type { AxeResults, Result } from "axe-core";
import { afterEach, beforeEach, describe, expect, it } from "vitest";
import { configureAxe } from "vitest-axe";
import { setTransportProvider } from "../../src/api/registry";
import { App } from "../../src/App";
import { apiBaseUrl } from "../../src/config/env";
import { LANGUAGES, messages, type Language } from "../../src/i18n";
import { STORAGE_KEYS } from "../../src/state/storage";
import { ids } from "../mock-backend/fixtures";
import { createMockTransport, type MockTransport } from "../mock-backend/transport";

const axe = configureAxe({
  rules: {
    // jsdom has no layout or rendering engine, so axe cannot compute colour
    // contrast there. Contrast is measured in a real browser by the Lighthouse
    // run (`npm run lighthouse`) instead.
    "color-contrast": { enabled: false },
  },
});

type Messages = (typeof messages)[Language];

interface ScreenCase {
  name: string;
  path: string;
  /** Resolves once the screen shows its Mock_Backend data. */
  ready: (m: Messages) => Promise<void>;
}

const SCREENS: readonly ScreenCase[] = [
  {
    name: "Camera/Upload",
    path: "/",
    ready: async () => {
      await screen.findByTestId("pending-pages", undefined, { timeout: 3000 });
    },
  },
  {
    name: "Page Review",
    path: `/pages/${ids.page}`,
    ready: async () => {
      await waitFor(() => expect(screen.queryAllByRole("article").length).toBeGreaterThan(0), { timeout: 3000 });
    },
  },
  {
    name: "Customers",
    path: "/customers",
    ready: async (m) => {
      await waitFor(
        () => {
          const list = screen.getByRole("list", { name: m["customers.listLabel"] });
          expect(list.querySelectorAll("article").length).toBeGreaterThan(0);
        },
        { timeout: 3000 },
      );
    },
  },
  {
    name: "Reminders",
    path: "/reminders",
    ready: async (m) => {
      const card = await waitFor(
        () => {
          const el = document.querySelector<HTMLElement>("[data-candidate]");
          if (el === null) throw new Error("no reminder candidate yet");
          return el;
        },
        { timeout: 3000 },
      );
      await within(card).findByRole("button", { name: m["reminders.settings.save"] }, { timeout: 3000 });
    },
  },
  {
    name: "Question Box",
    path: "/ask",
    ready: async (m) => {
      await screen.findByLabelText(m["ask.fieldLabel"], undefined, { timeout: 3000 });
    },
  },
  {
    name: "Reports",
    path: "/reports",
    ready: async (m) => {
      // No import in progress: the empty state and the upload button.
      await screen.findByText(m["reports.emptyTitle"], undefined, { timeout: 3000 });
      await screen.findByRole("button", { name: m["reports.upload"] }, { timeout: 3000 });
    },
  },
];

/** Waits until no loading placeholder or busy region is left on the screen. */
async function settled(): Promise<void> {
  await waitFor(
    () => {
      expect(document.querySelector('[data-decor="skeleton"]')).toBeNull();
      expect(document.querySelector('[aria-busy="true"]')).toBeNull();
    },
    { timeout: 3000 },
  );
}

function blocking(results: AxeResults): Result[] {
  return results.violations.filter((v) => v.impact === "serious" || v.impact === "critical");
}

function describeViolations(found: Result[]): string {
  return found
    .map((v) => `${v.id} (${v.impact}): ${v.help}\n  ${v.nodes.map((n) => n.target.join(" ")).join("\n  ")}`)
    .join("\n");
}

let mock: MockTransport;

beforeEach(() => {
  mock = createMockTransport({ baseUrl: apiBaseUrl() });
  setTransportProvider(() => mock.transport);
});

afterEach(() => {
  expect(mock.unhandled).toEqual([]);
  setTransportProvider(null);
});

describe("Accessibility: six screens x three Languages", () => {
  for (const lang of LANGUAGES) {
    for (const s of SCREENS) {
      it(`${s.name} in ${lang} has no serious or critical axe violations`, async () => {
        localStorage.setItem(STORAGE_KEYS.lang, lang);
        window.history.pushState({}, "", s.path);
        render(<App />);
        const m = messages[lang];
        await s.ready(m);
        await settled();
        expect(document.documentElement.lang).not.toBe("");
        const results = await axe(document.body);
        // axe really checked the screen (not an empty body).
        expect(results.passes.length).toBeGreaterThan(0);
        const found = blocking(results);
        expect(found, describeViolations(found)).toEqual([]);
      });
    }
  }
});
