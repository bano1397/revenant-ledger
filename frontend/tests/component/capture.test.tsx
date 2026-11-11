/**
 * Camera/Upload screen, waiting pages, multi-file hand-off and reading state
 * (Requirements 8.1 to 8.15, 9.1, 9.2, 9.8, 17.8), against the Mock_Backend
 * transport.
 */
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { setTransportProvider } from "../../src/api/registry";
import { pages as pageApi } from "../../src/api/endpoints";
import type { Page } from "../../src/api/schemas";
import { resolveImageUrl } from "../../src/api/urls";
import { apiBaseUrl } from "../../src/config/env";
import { PHOTO_SAFE_AFTER_MS, ReadingState } from "../../src/features/capture/ReadingState";
import { messages } from "../../src/i18n";
import { MAX_PHOTO_BYTES } from "../../src/lib/validators";
import { LanguageProvider } from "../../src/state/LanguageProvider";
import { clearPendingImportFiles, peekPendingImportFiles } from "../../src/state/pendingImportFiles";
import { STORAGE_KEYS } from "../../src/state/storage";
import { openAt } from "../helpers/renderApp";
import { fixtures } from "../mock-backend/fixtures";
import { errorResponse, type FormBody } from "../mock-backend/handler";
import { createMockTransport, type MockTransport } from "../mock-backend/transport";

const en = messages.en;
const PAGE_ID = fixtures.page.page_id;

let mock: MockTransport;
/** Every request the client sent, as `METHOD path`, including ones the override answered. */
let sent: string[];
/** Full URLs of every request, for checking query strings. */
let urls: string[];
/** Optional per-request override; return undefined to let the Mock_Backend answer. */
let override: ((path: string, init: RequestInit) => Promise<Response> | undefined) | undefined;
const original = { create: URL.createObjectURL, revoke: URL.revokeObjectURL };

beforeEach(() => {
  mock = createMockTransport({ baseUrl: apiBaseUrl() });
  sent = [];
  urls = [];
  override = undefined;
  setTransportProvider(() => (url, init) => {
    const path = new URL(url).pathname;
    sent.push(`${(init.method ?? "GET").toUpperCase()} ${path}`);
    urls.push(url);
    return override?.(path, init) ?? mock.transport(url, init);
  });
  let n = 0;
  Object.assign(URL, { createObjectURL: vi.fn(() => `blob:photo-${++n}`), revokeObjectURL: vi.fn() });
});

afterEach(() => {
  expect(mock.unhandled).toEqual([]);
  setTransportProvider(null);
  clearPendingImportFiles();
  Object.assign(URL, { createObjectURL: original.create, revokeObjectURL: original.revoke });
  window.history.pushState({}, "", "/");
  vi.restoreAllMocks();
  vi.useRealTimers();
});

const photo = (name = "page.jpg", type = "image/jpeg", bytes = 2048) => new File([new Uint8Array(bytes)], name, { type });
const posts = () => sent.filter((s) => s.startsWith("POST "));
/** Requests other than the waiting-pages list the screen loads on open. */
const sentExceptList = () => sent.filter((s) => s !== "GET /pages");
const input = () => screen.getByTestId("photo-input") as HTMLInputElement;
const yearBox = () => screen.getByRole("textbox", { name: en["capture.year"] });
const pageBox = () => screen.getByRole("textbox", { name: en["capture.pageNumber"] });
const readButton = () => screen.queryByRole("button", { name: en["capture.readPage"] });
const preview = () => screen.queryByRole("img", { name: en["capture.previewAlt"] });

function setup() {
  const user = userEvent.setup({ applyAccept: false });
  openAt("/");
  return user;
}

/** A transport answer that never arrives; it rejects with AbortError when the request is aborted. */
function hang(init: RequestInit): Promise<Response> {
  return new Promise((_, reject) => {
    init.signal?.addEventListener("abort", () => reject(new DOMException("aborted", "AbortError")));
  });
}

function uploadForm(): FormBody {
  const req = mock.state.log.find((r) => r.method === "POST" && r.path === "/pages");
  if (req === undefined) throw new Error("no POST /pages reached the Mock_Backend");
  return req.body as FormBody;
}

describe("capture screen", () => {
  it("opens one hidden JPEG/PNG/WebP input, with the rear camera only for take photo", async () => {
    const click = vi.spyOn(HTMLInputElement.prototype, "click").mockImplementation(() => undefined);
    const user = setup();
    expect(screen.getAllByRole("heading", { level: 1 })).toHaveLength(1);
    expect(input()).toHaveAttribute("accept", "image/jpeg,image/png,image/webp");
    await user.click(screen.getByRole("button", { name: en["capture.takePhoto"] }));
    expect(input()).toHaveAttribute("capture", "environment");
    expect(input().multiple).toBe(false);
    await user.click(screen.getByRole("button", { name: en["capture.chooseGallery"] }));
    expect(input()).not.toHaveAttribute("capture");
    expect(input().multiple).toBe(true);
    expect(click).toHaveBeenCalledTimes(2);
    expect(sentExceptList()).toEqual([]);
  });

  it.each([
    ["IMAGE_UNSUPPORTED_FORMAT", photo("notes.txt", "text/plain")],
    ["IMAGE_EMPTY", photo("empty.jpg", "image/jpeg", 0)],
    ["IMAGE_TOO_LARGE", photo("big.jpg", "image/jpeg", MAX_PHOTO_BYTES + 1)],
  ])("rejects a %s file before any request and keeps year and page number", async (code, file) => {
    const user = setup();
    await user.type(yearBox(), "2024");
    await user.type(pageBox(), "12");
    await user.upload(input(), file);
    expect(document.querySelector(`[data-error-code="${code}"]`)).not.toBeNull();
    expect(preview()).toBeNull();
    expect(readButton()).toBeNull();
    expect(yearBox()).toHaveValue("2024");
    expect(pageBox()).toHaveValue("12");
    expect(sentExceptList()).toEqual([]);
  });

  it("shows the preview within 1 s, replaces it on a new pick and sends nothing until the press", async () => {
    const user = setup();
    await user.upload(input(), photo("first.jpg"));
    expect(await screen.findByRole("img", { name: en["capture.previewAlt"] }, { timeout: 1000 })).toHaveAttribute(
      "src",
      "blob:photo-1",
    );
    await user.upload(input(), photo("second.png", "image/png"));
    await waitFor(() => expect(preview()).toHaveAttribute("src", "blob:photo-2"), { timeout: 1000 });
    expect(screen.getAllByRole("img", { name: en["capture.previewAlt"] })).toHaveLength(1);
    expect(readButton()).toBeEnabled();
    expect(sentExceptList()).toEqual([]);
  });

  it("sends only the file when year and page number are blank, then opens Page Review with playInk", async () => {
    const user = setup();
    await user.upload(input(), photo());
    await user.click(readButton() as HTMLElement);
    await waitFor(() => expect(window.location.pathname).toBe(`/pages/${PAGE_ID}`));
    expect(Object.keys(uploadForm())).toEqual(["file"]);
    expect((window.history.state as { usr?: unknown }).usr).toEqual({ playInk: true });
  });

  it("sends year and page_number when filled", async () => {
    const user = setup();
    await user.type(yearBox(), "2025");
    await user.type(pageBox(), "7");
    await user.upload(input(), photo());
    await user.click(readButton() as HTMLElement);
    await waitFor(() => expect(window.location.pathname).toBe(`/pages/${PAGE_ID}`));
    const form = uploadForm();
    expect(form.year).toEqual(["2025"]);
    expect(form.page_number).toEqual(["7"]);
    expect(form.file).toHaveLength(1);
  });

  it("shows an inline error for an out-of-range year and sends nothing", async () => {
    const user = setup();
    await user.type(yearBox(), "1800");
    await user.upload(input(), photo());
    await user.click(readButton() as HTMLElement);
    expect(screen.getByText(en["validation.yearRange"].replace("{min}", "1900").replace("{max}", "2100"))).toBeVisible();
    expect(sentExceptList()).toEqual([]);
  });

  it("shows the reading state with cancel; cancel aborts and returns to the same preview with inputs unchanged", async () => {
    let signal: AbortSignal | undefined;
    override = (path, init) => {
      if (path !== "/pages") return undefined;
      signal = init.signal ?? undefined;
      return hang(init);
    };
    const user = setup();
    await user.type(yearBox(), "2025");
    await user.type(pageBox(), "3");
    await user.upload(input(), photo());
    await user.click(readButton() as HTMLElement);
    const reading = await screen.findByTestId("reading-state");
    expect(within(reading).getByText(en["capture.reading"])).toBeVisible();
    expect(within(reading).getByText(en["capture.readingHint"].replace("{seconds}", "60"))).toBeVisible();
    expect(readButton()).toBeNull();
    await user.click(within(reading).getByRole("button", { name: en["capture.cancel"] }));
    expect(signal?.aborted).toBe(true);
    expect(screen.queryByTestId("reading-state")).toBeNull();
    expect(preview()).toHaveAttribute("src", "blob:photo-1");
    expect(readButton()).toBeEnabled();
    expect(yearBox()).toHaveValue("2025");
    expect(pageBox()).toHaveValue("3");
    expect(posts()).toEqual(["POST /pages"]);
  });

  it("sends one request for a double press", async () => {
    override = (path, init) => (path === "/pages" ? hang(init) : undefined);
    const user = setup();
    await user.upload(input(), photo());
    const button = readButton() as HTMLElement;
    fireEvent.click(button);
    fireEvent.click(button);
    await screen.findByTestId("reading-state");
    expect(posts()).toEqual(["POST /pages"]);
    await user.click(screen.getByRole("button", { name: en["capture.cancel"] }));
  });

  it("retries a stored page through POST /pages/{id}/read, never uploading again", async () => {
    mock.state.queued.push({ method: "POST", path: "/pages", response: errorResponse("READER_TIMEOUT") });
    const user = setup();
    await user.upload(input(), photo());
    await user.click(readButton() as HTMLElement);
    const again = await screen.findByRole("button", { name: en["errorScreen.readAgain"] });
    expect(again).toBeEnabled();
    expect(readButton()).toBeNull();
    await user.click(again);
    await waitFor(() => expect(window.location.pathname).toBe(`/pages/${PAGE_ID}`));
    expect(posts()).toEqual(["POST /pages", `POST /pages/${PAGE_ID}/read`]);
  });

  it("keeps the photo after a failure without page_id and uploads again only on try again", async () => {
    let failures = 1;
    override = (path, init) =>
      path === "/pages" && init.method === "POST" && failures-- > 0 ? Promise.reject(new TypeError("Failed to fetch")) : undefined;
    const user = setup();
    await user.type(yearBox(), "2025");
    await user.upload(input(), photo("kept.jpg"));
    await user.click(readButton() as HTMLElement);
    const tryAgain = await screen.findByRole("button", { name: en["errorScreen.retry"] });
    expect(document.querySelector('[data-error-code="NETWORK_ERROR"]')).not.toBeNull();
    expect(preview()).toHaveAttribute("src", "blob:photo-1");
    expect(yearBox()).toHaveValue("2025");
    expect(readButton()).toBeNull();
    expect(posts()).toEqual(["POST /pages"]);
    await user.click(tryAgain);
    await waitFor(() => expect(window.location.pathname).toBe(`/pages/${PAGE_ID}`));
    expect(posts()).toEqual(["POST /pages", "POST /pages"]);
    expect(uploadForm().file).toEqual([{ filename: "kept.jpg", contentType: "image/jpeg", size: 2048 }]);
    expect(uploadForm().year).toEqual(["2025"]);
  });

  it("writes the photo to no web storage", async () => {
    const setItem = vi.spyOn(Storage.prototype, "setItem");
    override = (path, init) => (path === "/pages" ? hang(init) : undefined);
    const user = setup();
    await user.type(yearBox(), "2025");
    await user.upload(input(), photo());
    await user.click(readButton() as HTMLElement);
    await screen.findByTestId("reading-state");
    const allowed = new Set<string>(Object.values(STORAGE_KEYS));
    expect(setItem.mock.calls.filter(([key]) => !allowed.has(key))).toEqual([]);
    expect(sessionStorage.length).toBe(0);
    for (let i = 0; i < localStorage.length; i += 1) expect(allowed.has(localStorage.key(i) ?? "")).toBe(true);
    await user.click(screen.getByRole("button", { name: en["capture.cancel"] }));
  });
});

const basePage = fixtures.pages.items.find((p) => p.status === "pending_read") as Page;
const waiting = (page_id: string, created_at: string, page_number: number | null): Page => ({
  ...basePage,
  page_id,
  created_at,
  page_number,
});
const listBody = (items: Page[]) =>
  Promise.resolve(
    new Response(JSON.stringify({ items, total: items.length, limit: 50, offset: 0 }), {
      status: 200,
      headers: { "Content-Type": "application/json" },
    }),
  );
const isList = (path: string, init: RequestInit) => path === "/pages" && (init.method ?? "GET").toUpperCase() === "GET";
const name = (n: number) => en["capture.pending.pageNumber"].replace("{number}", String(n));
const readAgainFor = (pageName: string) =>
  screen.getByRole("button", { name: en["capture.pending.readAgainPage"].replace("{name}", pageName) });

describe("waiting pages", () => {
  it("asks for pending_read pages (limit 50) and shows them newest first with thumbnail and page number", async () => {
    const items = [
      waiting("page-old", "2025-11-01T08:00:00Z", 3),
      waiting("page-new", "2025-11-20T08:00:00Z", 9),
      waiting("page-mid", "2025-11-10T08:00:00Z", null),
    ];
    override = (path, init) => (isList(path, init) ? listBody(items) : undefined);
    setup();
    const list = await screen.findByTestId("pending-pages");
    const rows = within(list).getAllByTestId("pending-page");
    expect(rows.map((r) => r.getAttribute("data-page-id"))).toEqual(["page-new", "page-mid", "page-old"]);
    expect(within(rows[0]).getByText(name(9))).toBeVisible();
    expect(within(rows[1]).getByText(en["capture.pending.noPageNumber"])).toBeVisible();
    expect(within(rows[0]).getByRole("img")).toHaveAttribute("src", resolveImageUrl(pageApi.pageImagePath("page-new")));
    const query = new URL(urls[0]).searchParams;
    expect(query.get("status")).toBe("pending_read");
    expect(query.get("limit")).toBe("50");
    expect(sentExceptList()).toEqual([]);
  });

  it("shows a failed list with try again while take photo and gallery stay usable", async () => {
    let failures = 1;
    override = (path, init) =>
      isList(path, init) && failures-- > 0 ? Promise.reject(new TypeError("Failed to fetch")) : undefined;
    const user = setup();
    const alert = await screen.findByTestId("pending-pages-error");
    expect(within(alert).getByText(en["capture.pending.loadFailed"])).toBeVisible();
    expect(screen.getByRole("button", { name: en["capture.takePhoto"] })).toBeEnabled();
    expect(screen.getByRole("button", { name: en["capture.chooseGallery"] })).toBeEnabled();
    await user.upload(input(), photo());
    expect(readButton()).toBeEnabled();
    await user.click(within(alert).getByRole("button", { name: en["capture.pending.retry"] }));
    const list = await screen.findByTestId("pending-pages");
    expect(within(list).getAllByTestId("pending-page").map((r) => r.getAttribute("data-page-id"))).toEqual([
      basePage.page_id,
    ]);
    expect(sent.filter((s) => s === "GET /pages")).toHaveLength(2);
    expect(posts()).toEqual([]);
  });

  it("reads a waiting page again through POST /pages/{id}/read and opens Page Review with playInk", async () => {
    override = (path, init) => (isList(path, init) ? listBody([waiting(PAGE_ID, "2025-11-20T08:00:00Z", 12)]) : undefined);
    const user = setup();
    await screen.findByTestId("pending-pages");
    await user.click(readAgainFor(name(12)));
    await waitFor(() => expect(window.location.pathname).toBe(`/pages/${PAGE_ID}`));
    expect(posts()).toEqual([`POST /pages/${PAGE_ID}/read`]);
    expect((window.history.state as { usr?: unknown }).usr).toEqual({ playInk: true });
  });
});

describe("multi-file gallery selection", () => {
  it("hands two or more files to the Old-Register flow and uploads nothing", async () => {
    vi.spyOn(HTMLInputElement.prototype, "click").mockImplementation(() => undefined);
    const user = setup();
    await user.click(screen.getByRole("button", { name: en["capture.chooseGallery"] }));
    await user.upload(input(), [photo("p1.jpg"), photo("p2.png", "image/png"), photo("p3.jpg")]);
    const offer = await screen.findByTestId("multi-offer");
    expect(within(offer).getByText(en["capture.multi.title"].replace("{count}", "3"))).toBeVisible();
    expect(peekPendingImportFiles().map((f) => f.name)).toEqual(["p1.jpg", "p2.png", "p3.jpg"]);
    expect(preview()).toBeNull();
    expect(readButton()).toBeNull();
    await user.click(within(offer).getByRole("button", { name: en["capture.multi.open"] }));
    await waitFor(() => expect(window.location.pathname).toBe("/reports"));
    expect(posts()).toEqual([]);
  });
});

describe("ReadingState", () => {
  function show() {
    return render(
      <LanguageProvider>
        <ReadingState photoUrl="blob:photo" onCancel={() => undefined} />
      </LanguageProvider>,
    );
  }

  it("adds the photo-is-safe message after 20 s and sweeps the lantern", () => {
    vi.useFakeTimers();
    show();
    expect(screen.getByTestId("lantern-sweep")).toHaveAttribute("data-motion", "sweep");
    expect(screen.getByTestId("lantern-sweep").className).toContain("animate-gk-sweep");
    act(() => {
      vi.advanceTimersByTime(PHOTO_SAFE_AFTER_MS - 1);
    });
    expect(screen.queryByTestId("photo-safe")).toBeNull();
    act(() => {
      vi.advanceTimersByTime(1);
    });
    expect(screen.getByTestId("photo-safe")).toHaveTextContent(en["capture.photoSafe"]);
  });

  it("is static under Reduced_Motion", () => {
    const win = window as { matchMedia?: unknown };
    const before = win.matchMedia;
    win.matchMedia = vi.fn(() => ({ matches: true, addEventListener: vi.fn(), removeEventListener: vi.fn() }));
    try {
      show();
      const sweep = screen.getByTestId("lantern-sweep");
      expect(sweep).toHaveAttribute("data-motion", "static");
      expect(sweep.className).not.toContain("animate-");
    } finally {
      win.matchMedia = before;
    }
  });
});
