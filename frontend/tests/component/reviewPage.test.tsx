/**
 * Page Review, task 8.1 (Requirements 10.1 to 10.9, 10.19, 10.32, 6.4,
 * 15.17, 17.3): loading, Page_Card display, partial loads and not found,
 * against the Mock_Backend transport.
 */
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useEffect } from "react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { rows as rowsApi } from "../../src/api/endpoints";
import { setTransportProvider } from "../../src/api/registry";
import type { Transport } from "../../src/api/transport";
import { AppRoutes } from "../../src/App";
import { AppShell } from "../../src/components/AppShell";
import { apiBaseUrl } from "../../src/config/env";
import { ReviewProvider, useReview, type RowActionResult } from "../../src/features/review/ReviewContext";
import { initialRowState, rowReducer, sortRows } from "../../src/features/review/rowState";
import { messages } from "../../src/i18n";
import { DemoProvider } from "../../src/state/DemoProvider";
import { LanguageProvider } from "../../src/state/LanguageProvider";
import { NoticeProvider } from "../../src/state/NoticeProvider";
import { OnlineProvider } from "../../src/state/OnlineProvider";
import { makeRow } from "../helpers/pageRow";
import { copy, ids } from "../mock-backend/fixtures";
import { createMockTransport, type MockTransport } from "../mock-backend/transport";

const en = messages.en;
let mock: MockTransport;
let transport: Transport;

beforeEach(() => {
  mock = createMockTransport({ baseUrl: apiBaseUrl() });
  transport = mock.transport;
  setTransportProvider(() => transport);
});

afterEach(() => {
  expect(mock.unhandled).toEqual([]);
  setTransportProvider(null);
  vi.restoreAllMocks();
});

function renderReview(pageId: string = ids.page, state?: unknown) {
  return render(
    <LanguageProvider>
      <DemoProvider>
        <OnlineProvider>
          <NoticeProvider>
            <MemoryRouter initialEntries={[{ pathname: `/pages/${pageId}`, state }]}>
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

const cards = () => screen.queryAllByRole("article");
const card = (rowId: string) => cards().find((c) => c.dataset.rowId === rowId) as HTMLElement;
const fieldOf = (rowId: string, field: string) => card(rowId).querySelector(`[data-field="${field}"] dd`) as HTMLElement;

async function loaded(n = 4) {
  await waitFor(() => expect(cards()).toHaveLength(n));
}

describe("Page Review load and Page_Cards", () => {
  it("shows one card per row ordered by line_number, with the photo, zoom and a final count", async () => {
    mock.state.page.rows.reverse();
    renderReview();
    await loaded();
    expect(screen.getAllByRole("heading", { level: 1 })).toHaveLength(1);
    expect(cards().map((c) => c.dataset.rowId)).toEqual([
      ids.rowClean,
      ids.rowLowAmount,
      ids.rowUnclear,
      ids.rowUnresolved,
    ]);
    expect(screen.getByRole("img", { name: en["review.photoAlt"] })).toHaveAttribute(
      "src",
      `${apiBaseUrl()}/pages/${ids.page}/image`,
    );
    expect(screen.getByText("4 lines on this page")).toHaveAttribute("data-row-count", "final");
    const rowsRequest = mock.state.log.find((r) => r.path === `/pages/${ids.page}/rows`);
    expect(rowsRequest?.query).toMatchObject({ limit: "200", offset: "0" });
  });

  it("shows the five fields, Rupee_Display, type label and status of a clean row", async () => {
    renderReview();
    await loaded();
    const c = card(ids.rowClean);
    expect(within(c).getByRole("heading", { level: 2 })).toHaveTextContent("Line 1");
    expect(fieldOf(ids.rowClean, "date")).toHaveTextContent("18 November 2025");
    expect(fieldOf(ids.rowClean, "customer")).toHaveTextContent("Ali Raza");
    expect(fieldOf(ids.rowClean, "item")).toHaveTextContent("doodh 2 kg");
    expect(fieldOf(ids.rowClean, "amount_paisa")).toHaveTextContent("Rs. 450");
    expect(fieldOf(ids.rowClean, "type")).toHaveTextContent(en["entryType.udhaar"]);
    expect(c.querySelector('[data-status-chip="proposed"]')).toHaveTextContent(en["review.status.proposed"]);
    expect(within(c).getByRole("img", { name: "Handwriting of line 1" })).toHaveAttribute(
      "src",
      `${apiBaseUrl()}/pages/${ids.page}/rows/${ids.rowClean}/crop`,
    );
  });

  it("shows an unclear field as 'unclear' and never its value", async () => {
    const item = mock.state.page.rows.find((r) => r.row_id === ids.rowUnclear)!.fields.item;
    item.current = "GUESSED-ITEM";
    item.raw_text = "GUESSED-RAW";
    renderReview();
    await loaded();
    const dd = fieldOf(ids.rowUnclear, "item");
    expect(dd).toHaveTextContent(en["field.unclear"]);
    expect(dd.querySelector('[data-unclear="true"]')).not.toBeNull();
    expect(card(ids.rowUnclear)).not.toHaveTextContent("GUESSED");
  });

  it("marks missing fields, and shows reader warnings and the duplicate warning", async () => {
    const clean = mock.state.page.rows.find((r) => r.row_id === ids.rowClean)!;
    clean.warnings = ["line location unknown", "ink smudge"];
    mock.state.entries.push({
      ...copy(mock.state.entries[0]),
      id: "entry-dup",
      amount_paisa: 45_000,
      entry_date: "2025-11-18",
    });
    renderReview();
    await loaded();
    expect(fieldOf(ids.rowUnresolved, "customer")).toHaveTextContent(en["review.needsAnswer"]);
    expect(fieldOf(ids.rowUnresolved, "amount_paisa").querySelector("[data-missing]")).toBeNull();
    const c = card(ids.rowClean);
    expect(c).toHaveTextContent(en["review.duplicate"]);
    expect(c).toHaveTextContent(en["review.warning.locationUnknown"]);
    expect(c).toHaveTextContent(`${en["review.warning.other"]}ink smudge`);
  });

  it("replaces a failed crop with a text placeholder and keeps the fields", async () => {
    renderReview();
    await loaded();
    const c = card(ids.rowLowAmount);
    fireEvent.error(within(c).getByRole("img", { name: "Handwriting of line 2" }));
    expect(c.querySelector('[data-crop="unavailable"]')).toHaveTextContent(en["review.cropUnavailable"]);
    expect(fieldOf(ids.rowLowAmount, "amount_paisa")).toHaveTextContent("Rs. 1,200");
    expect(card(ids.rowClean).querySelector('[data-crop="unavailable"]')).toBeNull();
  });

  it("sends only GET requests while the page loads and sits idle", async () => {
    renderReview();
    await loaded();
    await act(async () => {
      await new Promise((r) => setTimeout(r, 50));
    });
    expect(mock.state.log.length).toBeGreaterThan(0);
    expect(mock.state.log.filter((r) => r.method !== "GET")).toEqual([]);
  });

  it("zooms the photo from 100 to 400 percent in steps of 100", async () => {
    const user = userEvent.setup();
    renderReview();
    await loaded();
    const zoomIn = screen.getByRole("button", { name: en["review.zoomIn"] });
    const zoomOut = screen.getByRole("button", { name: en["review.zoomOut"] });
    const value = () => document.querySelector("[data-zoom-value]")?.getAttribute("data-zoom-value");
    expect(value()).toBe("100");
    expect(zoomOut).toBeDisabled();
    for (const expected of ["200", "300", "400"]) {
      await user.click(zoomIn);
      expect(value()).toBe(expected);
    }
    expect(zoomIn).toBeDisabled();
    await user.click(zoomOut);
    expect(value()).toBe("300");
  });

  it("scrolls to and focuses location.state.scrollToRowId", async () => {
    const scroll = vi.fn();
    Element.prototype.scrollIntoView = scroll;
    renderReview(ids.page, { scrollToRowId: ids.rowUnresolved });
    await loaded();
    await waitFor(() => expect(document.activeElement).toBe(card(ids.rowUnresolved)));
    expect(scroll).toHaveBeenCalledTimes(1);
  });
});

describe("Page Review failures", () => {
  it("keeps partly loaded rows visible with no final count, then completes on retry", async () => {
    const base = mock.state.page.rows[0];
    mock.state.page.rows = Array.from({ length: 205 }, (_, i) => ({
      ...copy(base),
      row_id: `row-x-${i + 1}`,
      line_number: i + 1,
      crop_url: `/pages/${ids.page}/rows/row-x-${i + 1}/crop`,
    }));
    let failSecondPage = true;
    transport = (url, init) => {
      if (failSecondPage && url.includes("/rows?") && url.includes("offset=200")) {
        return Promise.reject(new TypeError("Failed to fetch"));
      }
      return mock.transport(url, init);
    };
    const user = userEvent.setup();
    renderReview();
    await loaded(200);
    const alert = await screen.findByRole("alert");
    expect(alert.closest("[data-error-code]")).toHaveAttribute("data-error-code", "NETWORK_ERROR");
    expect(document.querySelector('[data-row-count="final"]')).toBeNull();
    expect(document.querySelector('[data-row-count="partial"]')).toHaveTextContent("200 lines loaded so far");
    failSecondPage = false;
    await user.click(screen.getByRole("button", { name: messages.en["errorScreen.retry"] }));
    await loaded(205);
    expect(document.querySelector('[data-row-count="final"]')).toHaveTextContent("205 lines on this page");
    expect(document.querySelector("[data-error-code]")).toBeNull();
  }, 15000);

  it("shows RecordNotFound with a button to / for PAGE_NOT_FOUND", async () => {
    renderReview("page-missing");
    const heading = await screen.findByRole("heading", { level: 1, name: en["review.notFound.title"] });
    expect(heading).toBeInTheDocument();
    expect(screen.getAllByRole("heading", { level: 1 })).toHaveLength(1);
    expect(screen.getByRole("link", { name: en["review.notFound.back"] })).toHaveAttribute("href", "/");
    expect(cards()).toHaveLength(0);
  });
});

describe("row reducer", () => {
  it("replaces a row on success and keeps it on failure, tracking pending per kind", () => {
    const row = makeRow();
    let s = rowReducer(initialRowState, { type: "loaded", rows: [row], replace: true });
    s = rowReducer(s, { type: "started", rowId: "r1", kind: "confirm" });
    s = rowReducer(s, { type: "started", rowId: "r1", kind: "reject" });
    expect([...(s.pending.get("r1") ?? [])]).toEqual(["confirm", "reject"]);
    const err = { error_code: "INTERNAL_ERROR", message: "x" } as never;
    s = rowReducer(s, { type: "failed", rowId: "r1", kind: "reject", error: err });
    expect(s.rows.get("r1")).toBe(row);
    expect(s.errors.get("r1")).toEqual({ kind: "reject", error: err });
    const confirmed = makeRow({}, { status: "confirmed" });
    s = rowReducer(s, { type: "succeeded", rowId: "r1", kind: "confirm", row: confirmed });
    expect(s.rows.get("r1")).toBe(confirmed);
    expect(s.pending.has("r1")).toBe(false);
    expect(s.errors.has("r1")).toBe(false);
  });

  it("sorts rows by line_number and keeps the order of equal numbers", () => {
    const a = makeRow({}, { row_id: "a", line_number: 2 });
    const b = makeRow({}, { row_id: "b", line_number: 1 });
    const c = makeRow({}, { row_id: "c", line_number: 2 });
    expect(sortRows([a, b, c]).map((r) => r.row_id)).toEqual(["b", "a", "c"]);
  });

  it("runRowAction sends one request per row and kind while one is in flight", async () => {
    const results: Promise<RowActionResult<unknown>>[] = [];
    function Probe() {
      const { runRowAction } = useReview();
      useEffect(() => {
        const send = (signal: AbortSignal) => rowsApi.rejectRow(ids.page, ids.rowClean, { signal });
        results.push(runRowAction(ids.rowClean, "reject", send, (r) => r));
        results.push(runRowAction(ids.rowClean, "reject", send, (r) => r));
      }, [runRowAction]);
      return null;
    }
    render(
      <LanguageProvider>
        <ReviewProvider pageId={ids.page}>
          <Probe />
        </ReviewProvider>
      </LanguageProvider>,
    );
    const [first, second] = await Promise.all(results.slice(0, 2));
    expect(first).toEqual(second);
    expect(first.ok).toBe(true);
    expect(mock.state.log.filter((r) => r.method === "POST")).toHaveLength(1);
  });
});
