/**
 * Draft screen of one reminder (Requirements 13.6 to 13.12, 13.21, 13.23,
 * 13.27, 3.19, 17.3), against the Mock_Backend.
 */
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it } from "vitest";
import { MemoryRouter, Route, Routes, useLocation } from "react-router-dom";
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
const draftPath = `/reminders/${ids.reminderDraft}`;
let mock: MockTransport;

function Probe() {
  const { pathname } = useLocation();
  return <p data-testid="probe">{pathname}</p>;
}

function open(path = draftPath) {
  localStorage.setItem(STORAGE_KEYS.lang, "en");
  return render(
    <LanguageProvider>
      <DemoProvider>
        <OnlineProvider>
          <NoticeProvider>
            <MemoryRouter initialEntries={[path]}>
              <Probe />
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

const editor = () => screen.findByRole<HTMLTextAreaElement>("textbox", { name: en["reminders.draft.message"] });
const counter = () => document.querySelector<HTMLElement>("[data-counter]")!;
const log = () => mock.state.log.map((r) => `${r.method} ${r.path}`);
const approves = () => log().filter((l) => l === `POST ${draftPath}/approve`);

beforeEach(() => {
  mock = createMockTransport({ baseUrl: apiBaseUrl() });
  setTransportProvider(() => mock.transport);
});

afterEach(() => {
  expect(mock.unhandled).toEqual([]);
  setTransportProvider(null);
});

describe("DraftScreen", () => {
  it("shows the message exactly as returned, in its direction, and sends nothing on load", async () => {
    open();
    const box = await editor();
    expect(box.value).toBe(fixtures.reminderDraft.message_text);
    expect(box).toHaveAttribute("dir", "rtl");
    expect(screen.getAllByRole("heading", { level: 1 })).toHaveLength(1);
    expect(document.querySelector("[data-status-chip='draft']")).toHaveTextContent(en["reminders.draft.statusDraft"]);
    expect(document.querySelector("[data-balance]")).toHaveTextContent(rupeeText(fixtures.reminderDraft.balance_paisa, "en"));
    expect(screen.getByText(fixtures.reminderDraft.oldest_unpaid_date)).toBeInTheDocument();
    expect(screen.getByRole("img", { name: en["reminders.draft.proofAlt"] })).toHaveAttribute(
      "src",
      expect.stringContaining(`/reminders/${ids.reminderDraft}/proof`),
    );
    expect(screen.queryByText(en["reminders.draft.unsaved"])).toBeNull();
    await new Promise((r) => setTimeout(r, 50));
    expect(log()).toEqual([`GET ${draftPath}`]);
    expect(approves()).toHaveLength(0);
  });

  it("counts code points and shows the over-limit state above 1,000", async () => {
    open();
    const box = await editor();
    fireEvent.change(box, { target: { value: "😀".repeat(1000) } });
    expect(counter()).toHaveTextContent("1,000 / 1,000");
    expect(counter()).toHaveAttribute("data-over-limit", "false");
    fireEvent.change(box, { target: { value: "😀".repeat(1001) } });
    expect(counter()).toHaveTextContent("1,001 / 1,000");
    expect(counter()).toHaveAttribute("data-over-limit", "true");
    expect(counter()).toHaveTextContent(en["reminders.draft.overLimit"].replace("{max}", "1,000"));
  });

  it("approve saves the unsaved edit first, then sends one approve and shows the approved screen", async () => {
    const user = userEvent.setup();
    open();
    const box = await editor();
    const typed = `${box.value}\nشکریہ`;
    fireEvent.change(box, { target: { value: typed } });
    const approve = screen.getByRole("button", { name: en["reminders.draft.approve"] });
    await user.click(approve);
    await user.click(approve);
    await screen.findByText(en["reminders.approved.status"]);
    // The approved screen prefetches the proof (a GET); the writes are exactly these two.
    expect(log().filter((l) => !l.startsWith("GET "))).toEqual([`PATCH ${draftPath}`, `POST ${draftPath}/approve`]);
    expect(mock.state.log.find((r) => r.method === "PATCH")?.body).toEqual({ message_text: typed });
    expect(document.querySelector("[data-final-text]")?.textContent).toBe(typed);
    expect(screen.queryByText(/delivered/i)).toBeNull();
  });

  it("MESSAGE_TEXT_INVALID keeps the typed text and approve sends no approve", async () => {
    const user = userEvent.setup();
    open();
    const box = await editor();
    fireEvent.change(box, { target: { value: "   " } });
    await user.click(screen.getByRole("button", { name: en["reminders.draft.save"] }));
    await waitFor(() => expect(box).toHaveAttribute("aria-invalid", "true"));
    expect(box.value).toBe("   ");
    await user.click(screen.getByRole("button", { name: en["reminders.draft.approve"] }));
    await waitFor(() => expect(log().filter((l) => l.startsWith("PATCH"))).toHaveLength(2));
    expect(approves()).toHaveLength(0);
    expect(box.value).toBe("   ");
  });

  it("REMINDER_STALE shows the current balance, keeps the text and re-drafts on request", async () => {
    const user = userEvent.setup();
    mock.state.queued.push({
      method: "POST",
      path: `${draftPath}/approve`,
      response: errorResponse("REMINDER_STALE", { balance_paisa: 70000 }),
    });
    open();
    const box = await editor();
    await user.click(screen.getByRole("button", { name: en["reminders.draft.approve"] }));
    const err = await waitFor(() => {
      const el = document.querySelector<HTMLElement>("[data-error-code='REMINDER_STALE']");
      if (el === null) throw new Error("no error screen");
      return el;
    });
    expect(err).toHaveTextContent(rupeeText(70000, "en"));
    expect(box.value).toBe(fixtures.reminderDraft.message_text);
    await user.click(within(err).getByRole("button", { name: en["errorScreen.discardRedraft"] }));
    await waitFor(() => expect(screen.getByTestId("probe").textContent).not.toBe(draftPath));
    expect(screen.getByTestId("probe").textContent).toMatch(/^\/reminders\/rem-/);
    expect(log()).toContain(`POST ${draftPath}/discard`);
    expect(log()).toContain("POST /reminders/drafts");
    expect(approves()).toHaveLength(1);
  });

  it("discard returns to the list without an open draft button for that customer", async () => {
    const user = userEvent.setup();
    open();
    await editor();
    await user.click(screen.getByRole("button", { name: en["reminders.draft.discard"] }));
    await waitFor(() => expect(screen.getByTestId("probe").textContent).toBe("/reminders"));
    const card = await waitFor(() => {
      const el = document.querySelector<HTMLElement>(`[data-candidate="${fixtures.reminderDraft.customer_id}"]`);
      if (el === null) throw new Error("no card");
      return el;
    });
    expect(within(card).queryByRole("button", { name: en["reminders.openDraft"] })).toBeNull();
    expect(approves()).toHaveLength(0);
  });

  it("an approved reminder opens read-only and a missing one shows not found", async () => {
    const { unmount } = open(`/reminders/${ids.reminderApproved}`);
    await screen.findByText(en["reminders.approved.status"]);
    expect(screen.queryByRole("textbox")).toBeNull();
    unmount();
    open("/reminders/rem-9999");
    expect(await screen.findByRole("heading", { level: 1, name: en["reminders.notFound.title"] })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: en["reminders.notFound.back"] })).toHaveAttribute("href", "/reminders");
  });
});
