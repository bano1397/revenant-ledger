/**
 * Approved reminder screen, sharing and history (Requirements 13.13 to 13.20,
 * 13.22, 13.24, 16.2, 16.6, 16.11), against the Mock_Backend.
 */
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { setTransportProvider } from "../../src/api/registry";
import { apiBaseUrl } from "../../src/config/env";
import { ReminderPage } from "../../src/features/reminders/ReminderPage";
import { RemindersPage } from "../../src/features/reminders/RemindersPage";
import { messages } from "../../src/i18n";
import { rupeeText } from "../../src/lib/money";
import { DemoProvider } from "../../src/state/DemoProvider";
import { LanguageProvider } from "../../src/state/LanguageProvider";
import { NoticeProvider } from "../../src/state/NoticeProvider";
import { OnlineProvider } from "../../src/state/OnlineProvider";
import { STORAGE_KEYS } from "../../src/state/storage";
import { errorResponse } from "../mock-backend/handler";
import { fixtures, ids } from "../mock-backend/fixtures";
import { createMockTransport, type MockTransport } from "../mock-backend/transport";

const en = messages.en;
const approvedPath = `/reminders/${ids.reminderApproved}`;
const proofPath = `${approvedPath}/proof`;
const share = fixtures.reminderApproved.share;
let mock: MockTransport;
let openSpy: ReturnType<typeof vi.fn>;
const originalUrl = { create: URL.createObjectURL, revoke: URL.revokeObjectURL };

function open(path = approvedPath) {
  localStorage.setItem(STORAGE_KEYS.lang, "en");
  return render(
    <LanguageProvider>
      <DemoProvider>
        <OnlineProvider>
          <NoticeProvider>
            <MemoryRouter initialEntries={[path]}>
              <Routes>
                <Route path="/reminders" element={<RemindersPage />} />
                <Route path="/reminders/:reminderId" element={<ReminderPage />} />
              </Routes>
            </MemoryRouter>
          </NoticeProvider>
        </OnlineProvider>
      </DemoProvider>
    </LanguageProvider>,
  );
}

/** Installs a Web Share API on `navigator` for one test. */
function installWebShare(share: (d: { text: string; files: File[] }) => Promise<void>, canShare = true) {
  const shareFn = vi.fn(share);
  const canShareFn = vi.fn(() => canShare);
  Object.defineProperty(navigator, "share", { value: shareFn, configurable: true, writable: true });
  Object.defineProperty(navigator, "canShare", { value: canShareFn, configurable: true, writable: true });
  return { shareFn, canShareFn };
}

const sendButton = () => screen.findByRole("button", { name: en["reminders.approved.send"] });
const saveButton = () => screen.getByRole("button", { name: en["reminders.approved.save"] });
const proofGets = () => mock.state.log.filter((r) => r.method === "GET" && r.path === proofPath);
const proofReady = () => waitFor(() => expect(proofGets()).toHaveLength(1));
const settle = () => new Promise((r) => setTimeout(r, 20));

beforeEach(() => {
  mock = createMockTransport({ baseUrl: apiBaseUrl() });
  setTransportProvider(() => mock.transport);
  openSpy = vi.fn(() => null);
  vi.spyOn(window, "open").mockImplementation(openSpy as unknown as typeof window.open);
});

afterEach(() => {
  expect(mock.unhandled).toEqual([]);
  setTransportProvider(null);
  vi.restoreAllMocks();
  Object.assign(URL, { createObjectURL: originalUrl.create, revokeObjectURL: originalUrl.revoke });
  delete (navigator as unknown as Record<string, unknown>).share;
  delete (navigator as unknown as Record<string, unknown>).canShare;
});

describe("ApprovedScreen", () => {
  it("shows the final text, the proof and plain wording that nothing was sent by the app", async () => {
    open();
    await sendButton();
    expect(screen.getAllByRole("heading", { level: 1 })).toHaveLength(1);
    expect(document.querySelector("[data-final-text]")?.textContent).toBe(fixtures.reminderApproved.message_text);
    expect(document.querySelector("[data-final-text]")).toHaveAttribute("dir", "ltr");
    expect(screen.getByText(en["reminders.approved.notSent"])).toBeInTheDocument();
    expect(screen.getByRole("img", { name: en["reminders.draft.proofAlt"] })).toHaveAttribute(
      "src",
      expect.stringContaining(proofPath),
    );
    for (const b of [await sendButton(), saveButton()]) expect(b.className).toMatch(/min-h-1[26]/);
    expect(document.body.textContent).not.toMatch(/\bsent\b|deliver/i);
    await proofReady();
    expect(proofGets()[0].query.download).toBeUndefined();
  });

  it("shares the text and the proof file through Web Share when files can be shared", async () => {
    const user = userEvent.setup();
    const { shareFn } = installWebShare(() => Promise.resolve());
    open();
    await proofReady();
    await settle();
    await user.click(await sendButton());
    await waitFor(() => expect(shareFn).toHaveBeenCalledTimes(1));
    const arg = shareFn.mock.calls[0][0];
    expect(arg.text).toBe(share.share_text);
    expect(arg.files).toHaveLength(1);
    expect(arg.files[0].name).toBe(share.proof_filename);
    expect(arg.files[0].type).toBe("image/png");
    expect(openSpy).not.toHaveBeenCalled();
    expect(proofGets()).toHaveLength(1);
  });

  it("opens the Backend share_link with noopener,noreferrer when Web Share with files is missing", async () => {
    const user = userEvent.setup();
    open();
    await user.click(await sendButton());
    expect(openSpy).toHaveBeenCalledTimes(1);
    expect(openSpy).toHaveBeenCalledWith(share.share_link, "_blank", "noopener,noreferrer");
  });

  it("opens share_link when canShare refuses the file", async () => {
    const user = userEvent.setup();
    const { shareFn } = installWebShare(() => Promise.resolve(), false);
    open();
    await proofReady();
    await settle();
    await user.click(await sendButton());
    expect(shareFn).not.toHaveBeenCalled();
    expect(openSpy).toHaveBeenCalledWith(share.share_link, "_blank", "noopener,noreferrer");
  });

  it("a cancelled share (AbortError) shows nothing and keeps both buttons enabled", async () => {
    const user = userEvent.setup();
    const { shareFn } = installWebShare(() => Promise.reject(new DOMException("cancelled", "AbortError")));
    open();
    await proofReady();
    await settle();
    await user.click(await sendButton());
    await waitFor(() => expect(shareFn).toHaveBeenCalledTimes(1));
    await settle();
    expect(screen.queryByRole("alert")).toBeNull();
    expect(await sendButton()).toBeEnabled();
    expect(saveButton()).toBeEnabled();
    expect(openSpy).not.toHaveBeenCalled();
  });

  it("a failed share shows the message and a share_link fallback, keeping the final text", async () => {
    const user = userEvent.setup();
    installWebShare(() => Promise.reject(new Error("boom")));
    open();
    await proofReady();
    await settle();
    await user.click(await sendButton());
    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent(en["reminders.approved.shareFailed"]);
    const link = within(alert).getByRole("link", { name: en["reminders.approved.openLink"] });
    expect(link).toHaveAttribute("href", share.share_link);
    expect(link).toHaveAttribute("target", "_blank");
    expect(link).toHaveAttribute("rel", "noopener noreferrer");
    expect(document.querySelector("[data-final-text]")?.textContent).toBe(fixtures.reminderApproved.message_text);
    expect(await sendButton()).toBeEnabled();
  });

  it("a failed proof fetch shows the message and the share_link fallback on tap", async () => {
    const user = userEvent.setup();
    mock.state.queued.push({ method: "GET", path: proofPath, response: errorResponse("PROOF_NOT_AVAILABLE") });
    const { shareFn } = installWebShare(() => Promise.resolve());
    open();
    await proofReady();
    await settle();
    await user.click(await sendButton());
    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent(en["reminders.approved.shareFailed"]);
    expect(within(alert).getByRole("link", { name: en["reminders.approved.openLink"] })).toHaveAttribute(
      "rel",
      "noopener noreferrer",
    );
    expect(shareFn).not.toHaveBeenCalled();
    expect(openSpy).not.toHaveBeenCalled();
  });

  it("save proof image downloads ?download=true named from proof_filename and revokes the URL", async () => {
    const user = userEvent.setup();
    const create = vi.fn(() => "blob:proof-1");
    const revoke = vi.fn();
    Object.assign(URL, { createObjectURL: create, revokeObjectURL: revoke });
    const clicked: HTMLAnchorElement[] = [];
    vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(function (this: HTMLAnchorElement) {
      clicked.push(this);
    });
    open();
    await proofReady();
    await user.click(saveButton());
    await waitFor(() => expect(clicked).toHaveLength(1));
    expect(clicked[0].download).toBe(share.proof_filename);
    expect(clicked[0].getAttribute("href")).toBe("blob:proof-1");
    expect(revoke).toHaveBeenCalledWith("blob:proof-1");
    expect(proofGets().map((r) => r.query.download)).toEqual([undefined, "true"]);
  });

  it("a failed download shows a message and leaves the screen unchanged", async () => {
    const user = userEvent.setup();
    open();
    await proofReady();
    mock.state.queued.push({ method: "GET", path: proofPath, response: errorResponse("PROOF_NOT_AVAILABLE") });
    await user.click(saveButton());
    expect(await screen.findByRole("alert")).toHaveTextContent(en["reminders.approved.saveFailed"]);
    expect(document.querySelector("[data-final-text]")?.textContent).toBe(fixtures.reminderApproved.message_text);
    expect(saveButton()).toBeEnabled();
    expect(await sendButton()).toBeEnabled();
  });
});

describe("HistoryTab", () => {
  it("lists approved reminders and drafts, 20 per request, with status, name, balance and ISO date", async () => {
    const user = userEvent.setup();
    const extra = Array.from({ length: 21 }, (_, i) => ({
      ...structuredClone(fixtures.reminderApproved),
      reminder_id: `rem-x${String(i).padStart(2, "0")}`,
      created_at: "2025-11-01T09:00:00Z",
      approved_at: "2025-11-02T09:00:00Z",
    }));
    mock.state.reminders.push(...extra);
    open("/reminders");
    expect(mock.state.log.filter((r) => r.path === "/reminders")).toHaveLength(0);
    await user.click(screen.getByRole("tab", { name: en["reminders.tabs.history"] }));
    const approved = await waitFor(() => {
      const el = document.querySelector<HTMLElement>("[data-history-section='approved']");
      if (el === null || el.querySelectorAll("[data-history-item]").length === 0) throw new Error("not loaded");
      return el;
    });
    const drafts = document.querySelector<HTMLElement>("[data-history-section='draft']")!;
    await waitFor(() => expect(drafts.querySelectorAll("[data-history-item]")).toHaveLength(1));
    expect(approved.querySelectorAll("[data-history-item]")).toHaveLength(20);
    const queries = mock.state.log.filter((r) => r.path === "/reminders").map((r) => r.query);
    expect(queries).toEqual(
      expect.arrayContaining([
        expect.objectContaining({ status: "approved", limit: "20", offset: "0" }),
        expect.objectContaining({ status: "draft", limit: "20", offset: "0" }),
      ]),
    );
    const first = approved.querySelector<HTMLElement>(`[data-history-item='${ids.reminderApproved}']`)!;
    expect(first).toHaveTextContent(fixtures.reminderApproved.customer_name);
    expect(first).toHaveTextContent(en["reminders.history.statusApproved"]);
    expect(first).toHaveTextContent(rupeeText(fixtures.reminderApproved.balance_paisa, "en"));
    expect(first.querySelector("[data-date]")?.textContent).toBe("2025-11-15");
    const draft = drafts.querySelector<HTMLElement>(`[data-history-item='${ids.reminderDraft}']`)!;
    expect(draft).toHaveTextContent(en["reminders.history.statusDraft"]);
    expect(draft.querySelector("[data-date]")?.textContent).toMatch(/^\d{4}-\d{2}-\d{2}$/);
    await user.click(within(approved).getByRole("button", { name: en["reminders.history.showMore"] }));
    await waitFor(() => expect(approved.querySelectorAll("[data-history-item]")).toHaveLength(22));
    expect(mock.state.log.filter((r) => r.path === "/reminders").map((r) => r.query)).toContainEqual(
      expect.objectContaining({ status: "approved", limit: "20", offset: "20" }),
    );
    expect(within(approved).queryByRole("button", { name: en["reminders.history.showMore"] })).toBeNull();
    expect(document.body.textContent).not.toMatch(/\bsent\b|deliver/i);
  });
});
