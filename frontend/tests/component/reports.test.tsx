/**
 * Old-Register import on the Reports screen (Requirements 15.1 to 15.11,
 * 15.18), against the Mock_Backend transport.
 */
import { act, fireEvent, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { setTransportProvider } from "../../src/api/registry";
import { apiBaseUrl } from "../../src/config/env";
import { setSessionImportId } from "../../src/features/reports/importSession";
import { POLL_INTERVAL_MS } from "../../src/features/reports/useImportPolling";
import { messages, translate } from "../../src/i18n";
import { renderErrorText } from "../../src/i18n/errorCatalog";
import {
  clearPendingImportFiles,
  peekPendingImportFiles,
  setPendingImportFiles,
} from "../../src/state/pendingImportFiles";
import { openAt } from "../helpers/renderApp";
import { errorResponse, type FormBody, type MockResponse } from "../mock-backend/handler";
import { createMockTransport, type MockTransport } from "../mock-backend/transport";

const en = messages.en;
const IMPORT_ID = "import-0001";
const POLL = `GET /imports/${IMPORT_ID}`;

let mock: MockTransport;
let sent: string[];
let override: ((path: string, init: RequestInit) => Promise<Response> | undefined) | undefined;

beforeEach(() => {
  mock = createMockTransport({ baseUrl: apiBaseUrl() });
  sent = [];
  override = undefined;
  setSessionImportId(null);
  clearPendingImportFiles();
  setTransportProvider(() => (url, init) => {
    const path = new URL(url).pathname;
    sent.push(`${(init.method ?? "GET").toUpperCase()} ${path}`);
    return override?.(path, init) ?? mock.transport(url, init);
  });
});

afterEach(() => {
  expect(mock.unhandled).toEqual([]);
  setTransportProvider(null);
  setSessionImportId(null);
  window.history.pushState({}, "", "/");
  vi.restoreAllMocks();
  vi.useRealTimers();
});

const photo = (name: string) => new File([new Uint8Array(512)], name, { type: "image/jpeg" });
const input = () => screen.getByTestId("import-input") as HTMLInputElement;
const yearBox = () => screen.getByRole("textbox", { name: en["reports.year"] });
const startButton = () => screen.getByRole("button", { name: en["reports.start"] });
const continueButton = () => screen.queryByRole("button", { name: en["reports.continue"] });
const fileItems = () => screen.queryAllByText(/^Photo \d+: /);
const imports = () => sent.filter((s) => s.includes("/imports"));
const polls = () => sent.filter((s) => s === POLL);

function pick(files: File[]) {
  const el = input();
  Object.defineProperty(el, "files", { value: files, configurable: true });
  fireEvent.change(el);
}

function respond(res: MockResponse): Promise<Response> {
  return Promise.resolve(
    new Response(JSON.stringify(res.json), { status: res.status, headers: { "Content-Type": "application/json" } }),
  );
}

/** Lets pending transport promises and React updates settle under fake timers. */
async function flush(ms = 0) {
  await act(async () => {
    await vi.advanceTimersByTimeAsync(ms);
  });
}

function importForm(): FormBody {
  const req = mock.state.log.find((r) => r.method === "POST" && r.path === "/imports");
  if (req === undefined) throw new Error("no POST /imports reached the Mock_Backend");
  return req.body as FormBody;
}

describe("reports screen: picking and starting", () => {
  it("shows the empty state with one h1 and a multi-file upload button, and sends nothing", () => {
    const click = vi.spyOn(HTMLInputElement.prototype, "click").mockImplementation(() => undefined);
    openAt("/reports");
    expect(screen.getAllByRole("heading", { level: 1 })).toHaveLength(1);
    expect(screen.getByText(en["reports.emptyHint"])).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: en["reports.upload"] }));
    expect(click).toHaveBeenCalledTimes(1);
    expect(input()).toHaveAttribute("accept", "image/jpeg,image/png,image/webp");
    expect(input()).toHaveAttribute("multiple");
    expect(sent).toEqual([]);
  });

  it("sends one POST /imports with every file and the year only after start", async () => {
    openAt("/reports");
    pick([photo("a.jpg"), photo("b.jpg")]);
    fireEvent.change(yearBox(), { target: { value: "2015" } });
    expect(fileItems()).toHaveLength(2);
    expect(sent).toEqual([]);
    fireEvent.click(startButton());
    await screen.findByText(en["reports.importTitle"]);
    expect(imports()).toEqual(["POST /imports"]);
    const form = importForm();
    expect(form.files).toHaveLength(2);
    expect(form.year).toEqual(["2015"]);
    expect(screen.queryByText(en["reports.emptyHint"])).toBeNull();
  });

  it("blocks the request for an invalid year and keeps the files and typed text", () => {
    openAt("/reports");
    pick([photo("a.jpg")]);
    fireEvent.change(yearBox(), { target: { value: "99" } });
    fireEvent.click(startButton());
    expect(screen.getByText(translate("en", "validation.yearRange", { min: 1900, max: 2100 }))).toBeInTheDocument();
    expect(yearBox()).toHaveAttribute("aria-invalid", "true");
    expect(yearBox()).toHaveValue("99");
    expect(fileItems()).toHaveLength(1);
    expect(sent).toEqual([]);
  });

  it("keeps every file after TOO_MANY_PAGES so one can be removed and start pressed again", async () => {
    openAt("/reports");
    pick(Array.from({ length: 31 }, (_, i) => photo(`p${i + 1}.jpg`)));
    fireEvent.click(startButton());
    await waitFor(() => expect(document.querySelector('[data-error-code="TOO_MANY_PAGES"]')).not.toBeNull());
    expect(fileItems()).toHaveLength(31);
    fireEvent.click(screen.getByRole("button", { name: "Remove photo 31" }));
    expect(fileItems()).toHaveLength(30);
    fireEvent.click(startButton());
    await screen.findByText(en["reports.importTitle"]);
    expect(imports()).toEqual(["POST /imports", "POST /imports"]);
  });

  it("keeps the files after IMPORT_TOO_LARGE and after a network failure, and retries only on press", async () => {
    const failures = ["large", "network"];
    override = (path) => {
      if (path !== "/imports") return undefined;
      const next = failures.shift();
      if (next === "large") return respond(errorResponse("IMPORT_TOO_LARGE"));
      if (next === "network") return Promise.reject(new TypeError("Failed to fetch"));
      return undefined;
    };
    openAt("/reports");
    pick([photo("a.jpg"), photo("b.jpg")]);
    fireEvent.click(startButton());
    await waitFor(() => expect(document.querySelector('[data-error-code="IMPORT_TOO_LARGE"]')).not.toBeNull());
    expect(fileItems()).toHaveLength(2);
    fireEvent.click(startButton());
    await waitFor(() => expect(document.querySelector('[data-error-code="NETWORK_ERROR"]')).not.toBeNull());
    expect(fileItems()).toHaveLength(2);
    expect(imports()).toHaveLength(2);
    fireEvent.click(screen.getByRole("button", { name: en["errorScreen.retry"] }));
    await screen.findByText(en["reports.importTitle"]);
    expect(imports()).toEqual(["POST /imports", "POST /imports", "POST /imports"]);
    expect(importForm().files).toHaveLength(2);
  });

  it("uses the files handed over in memory and empties the holder", () => {
    setPendingImportFiles([photo("x.jpg"), photo("y.jpg")]);
    openAt("/reports");
    expect(fileItems()).toHaveLength(2);
    expect(peekPendingImportFiles()).toEqual([]);
    expect(sent).toEqual([]);
  });
});

describe("reports screen: progress and polling", () => {
  it("shows rejected files and pages, opens a ready page, and reloads the import kept for the session", async () => {
    const view = openAt("/reports");
    pick([photo("a.jpg")]);
    fireEvent.click(startButton());
    await screen.findByText(en["reports.importTitle"]);
    expect(screen.getByText(renderErrorText("IMAGE_UNSUPPORTED_FORMAT", "en"))).toBeInTheDocument();
    expect(screen.getByText(renderErrorText("READER_BUSY", "en"))).toBeInTheDocument();
    expect(screen.getByRole("progressbar")).toHaveAttribute("aria-valuenow", "2");
    expect(polls()).toEqual([]);
    view.unmount();

    sent = [];
    const again = openAt("/reports");
    await screen.findByText(en["reports.importTitle"]);
    expect(imports()).toEqual([POLL]);
    expect(screen.queryByText(en["reports.emptyHint"])).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Open page 1" }));
    expect(window.location.pathname).toBe("/pages/page-0101");
    again.unmount();
  });

  it("polls every 3 s while processing, keeps progress on a failed poll and stops on completion", async () => {
    vi.useFakeTimers();
    mock.state.importRecord.pages = [
      { page_id: "page-0101", page_number: 1, status: "queued", last_error_code: null },
      { page_id: "page-0102", page_number: 2, status: "queued", last_error_code: null },
    ];
    let failNext = true;
    override = (path) => {
      if (path !== `/imports/${IMPORT_ID}` || !failNext) return undefined;
      failNext = false;
      return Promise.reject(new TypeError("Failed to fetch"));
    };
    openAt("/reports");
    pick([photo("a.jpg"), photo("b.jpg")]);
    fireEvent.click(startButton());
    await flush();
    expect(screen.getByText(en["reports.status.processing"])).toBeInTheDocument();
    expect(screen.getByText("0 of 2 pages done")).toBeInTheDocument();

    await flush(POLL_INTERVAL_MS - 1);
    expect(polls()).toEqual([]);
    await flush(1);
    expect(polls()).toHaveLength(1);
    expect(screen.getByText(en["reports.connectionProblem"])).toBeInTheDocument();
    expect(screen.getByText("0 of 2 pages done")).toBeInTheDocument();

    await flush(POLL_INTERVAL_MS);
    expect(polls()).toHaveLength(2);
    expect(screen.queryByText(en["reports.connectionProblem"])).toBeNull();
    await flush(POLL_INTERVAL_MS);
    expect(polls()).toHaveLength(3);
    expect(screen.getByText("2 of 2 pages done")).toBeInTheDocument();
    expect(screen.getByText(en["reports.status.completed_with_errors"])).toBeInTheDocument();

    await flush(POLL_INTERVAL_MS * 10);
    expect(polls()).toHaveLength(3);
  });

  it("stops polling when the screen unmounts", async () => {
    vi.useFakeTimers();
    mock.state.importRecord.pages = [{ page_id: "page-0101", page_number: 1, status: "queued", last_error_code: null }];
    const view = openAt("/reports");
    pick([photo("a.jpg")]);
    fireEvent.click(startButton());
    await flush();
    expect(screen.getByText(en["reports.status.processing"])).toBeInTheDocument();
    view.unmount();
    await flush(POLL_INTERVAL_MS * 10);
    expect(polls()).toEqual([]);
  });

  it("continues reading: disabled until answered, IMPORT_IN_PROGRESS keeps polling, then resumes", async () => {
    vi.useFakeTimers();
    mock.state.importRecord.pages = [
      { page_id: "page-0101", page_number: 1, status: "queued", last_error_code: null },
      { page_id: "page-0102", page_number: 2, status: "pending_read", last_error_code: "READER_BUSY" },
    ];
    let answerResume: ((r: Response) => void) | undefined;
    override = (path) => {
      if (path !== `/imports/${IMPORT_ID}/resume` || answerResume !== undefined) return undefined;
      return new Promise<Response>((resolve) => {
        answerResume = resolve;
      });
    };
    openAt("/reports");
    pick([photo("a.jpg"), photo("b.jpg")]);
    fireEvent.click(startButton());
    await flush();
    expect(screen.getByText(renderErrorText("READER_BUSY", "en"))).toBeInTheDocument();

    fireEvent.click(continueButton() as HTMLElement);
    await flush();
    expect(continueButton()).toBeDisabled();
    answerResume?.(await respond(errorResponse("IMPORT_IN_PROGRESS")));
    await flush();
    expect(continueButton()).toBeEnabled();
    expect(screen.getByText(renderErrorText("IMPORT_IN_PROGRESS", "en"))).toBeInTheDocument();

    // Polling goes on: page 1 is read, then the import finishes with page 2 still pending.
    await flush(POLL_INTERVAL_MS);
    await flush(POLL_INTERVAL_MS);
    expect(polls()).toHaveLength(2);
    expect(screen.getByText(en["reports.status.completed_with_errors"])).toBeInTheDocument();

    // Second press reaches the Mock_Backend: page 2 is queued and read on the next polls.
    fireEvent.click(continueButton() as HTMLElement);
    await flush();
    expect(sent.filter((s) => s.endsWith("/resume"))).toHaveLength(2);
    expect(screen.getByText(en["reports.status.processing"])).toBeInTheDocument();
    await flush(POLL_INTERVAL_MS);
    await flush(POLL_INTERVAL_MS);
    expect(polls()).toHaveLength(4);
    expect(continueButton()).toBeNull();
    expect(screen.getByRole("button", { name: "Open page 2" })).toBeInTheDocument();
  });
});
