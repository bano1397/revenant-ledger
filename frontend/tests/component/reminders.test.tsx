/**
 * Reminders screen: candidates, reminder settings and the draft options form
 * (Requirements 13.1 to 13.5, 13.25 to 13.27, 4.19), against the Mock_Backend.
 */
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it } from "vitest";
import { MemoryRouter, Route, Routes, useLocation } from "react-router-dom";
import { setTransportProvider } from "../../src/api/registry";
import { apiBaseUrl } from "../../src/config/env";
import { RemindersPage } from "../../src/features/reminders/RemindersPage";
import { messages, type Language } from "../../src/i18n";
import { DemoProvider } from "../../src/state/DemoProvider";
import { LanguageProvider } from "../../src/state/LanguageProvider";
import { NoticeProvider } from "../../src/state/NoticeProvider";
import { OnlineProvider } from "../../src/state/OnlineProvider";
import { STORAGE_KEYS } from "../../src/state/storage";
import { errorResponse } from "../mock-backend/handler";
import { fixtures, ids } from "../mock-backend/fixtures";
import { createMockTransport, type MockTransport } from "../mock-backend/transport";

const en = messages.en;
let mock: MockTransport;

function Probe() {
  const { pathname } = useLocation();
  return <p data-testid="probe">{pathname}</p>;
}

function open(opts: { lang?: Language; state?: unknown } = {}) {
  localStorage.setItem(STORAGE_KEYS.lang, opts.lang ?? "en");
  return render(
    <LanguageProvider>
      <DemoProvider>
        <OnlineProvider>
          <NoticeProvider>
            <MemoryRouter initialEntries={[{ pathname: "/reminders", state: opts.state }]}>
              <Routes>
                <Route path="/reminders" element={<RemindersPage />} />
                <Route path="/reminders/:reminderId" element={<Probe />} />
              </Routes>
            </MemoryRouter>
          </NoticeProvider>
        </OnlineProvider>
      </DemoProvider>
    </LanguageProvider>,
  );
}

async function card(customerId: string): Promise<HTMLElement> {
  return waitFor(() => {
    const el = document.querySelector<HTMLElement>(`[data-candidate="${customerId}"]`);
    if (el === null) throw new Error(`no card ${customerId}`);
    return el;
  });
}

async function settingsLoaded(c: HTMLElement): Promise<void> {
  await within(c).findByRole("button", { name: en["reminders.settings.save"] });
}

function requests(method: string, path: string) {
  return mock.state.log.filter((r) => r.method === method && r.path === path);
}

beforeEach(() => {
  mock = createMockTransport({ baseUrl: apiBaseUrl() });
  setTransportProvider(() => mock.transport);
});

afterEach(() => {
  expect(mock.unhandled).toEqual([]);
  setTransportProvider(null);
});

describe("RemindersPage candidates", () => {
  it("shows the candidates in Backend order with balance, days, ISO date, proof and open draft", async () => {
    const user = userEvent.setup();
    open();
    expect(screen.getAllByRole("heading", { level: 1 })).toHaveLength(1);
    await card(ids.customerAli);
    const cards = [...document.querySelectorAll<HTMLElement>("[data-candidate]")];
    expect(cards.map((c) => c.dataset.candidate)).toEqual(fixtures.reminderCandidates.items.map((c) => c.customer_id));
    const ali = cards[0] as HTMLElement;
    expect(ali).toHaveTextContent("2025-09-15");
    expect(ali).toHaveTextContent(en["reminders.daysOverdue"].replace("{days}", "66"));
    expect(ali.querySelector('[data-flag="proof"]')).toHaveTextContent(en["reminders.proof"]);
    expect(within(ali).queryByRole("button", { name: en["reminders.openDraft"] })).toBeNull();

    const sana = await card("cust-sana");
    await user.click(within(sana).getByRole("button", { name: en["reminders.openDraft"] }));
    expect(screen.getByTestId("probe")).toHaveTextContent(`/reminders/${ids.reminderDraft}`);
    expect(requests("POST", "/reminders/drafts")).toHaveLength(0);
  });

  it("shows the empty state when nobody owes money", async () => {
    for (const s of Object.values(mock.state.settings)) s.do_not_remind = true;
    open();
    expect(await screen.findByText(en["reminders.empty"])).toBeInTheDocument();
    expect(document.querySelector("[data-candidate]")).toBeNull();
  });

  it("shows an error with try again and no list, then loads on retry", async () => {
    const user = userEvent.setup();
    mock.state.queued.push({
      method: "GET",
      path: "/reminders/candidates",
      response: errorResponse("INTERNAL_ERROR"),
    });
    open();
    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent(en["reminders.loadFailed"]);
    expect(document.querySelector("[data-candidate]")).toBeNull();
    await user.click(within(alert).getByRole("button", { name: en["reminders.tryAgain"] }));
    await card(ids.customerAli);
    expect(screen.queryByText(en["reminders.loadFailed"])).toBeNull();
    expect(requests("GET", "/reminders/candidates")).toHaveLength(2);
  });
});

describe("ReminderSettingsForm", () => {
  it("saves only after the button, then do-not-remind disables writing with icon and text", async () => {
    const user = userEvent.setup();
    open();
    const ali = await card(ids.customerAli);
    await settingsLoaded(ali);
    await user.click(within(ali).getByRole("checkbox", { name: en["reminders.settings.doNotRemind"] }));
    expect(requests("PUT", `/customers/${ids.customerAli}/reminder-settings`)).toHaveLength(0);
    expect(within(ali).getByRole("button", { name: en["reminders.writeReminder"] })).toBeEnabled();

    await user.click(within(ali).getByRole("button", { name: en["reminders.settings.save"] }));
    await within(ali).findByText(en["reminders.settings.saved"]);
    const puts = requests("PUT", `/customers/${ids.customerAli}/reminder-settings`);
    expect(puts.map((r) => r.body)).toEqual([{ do_not_remind: true, phone: "923004445566" }]);
    expect(within(ali).getByRole("button", { name: en["reminders.writeReminder"] })).toBeDisabled();
    const flag = ali.querySelector('[data-flag="do-not-remind"]');
    expect(flag).toHaveTextContent(en["reminders.doNotRemind"]);
    expect(flag?.querySelector("[data-icon]")).not.toBeNull();
    expect(ali).toHaveTextContent(en["reminders.doNotRemindReason"]);
  });

  it("sends the phone unchanged and keeps the typed text and saved values on INVALID_PHONE", async () => {
    const user = userEvent.setup();
    open();
    const ali = await card(ids.customerAli);
    await settingsLoaded(ali);
    const phone = within(ali).getByLabelText(en["reminders.settings.phone"]);
    await user.clear(phone);
    await user.type(phone, " 12ab ");
    await user.click(within(ali).getByRole("button", { name: en["reminders.settings.save"] }));
    await waitFor(() => expect(phone).toHaveAttribute("aria-invalid", "true"));
    const puts = requests("PUT", `/customers/${ids.customerAli}/reminder-settings`);
    expect(puts.map((r) => r.body)).toEqual([{ do_not_remind: false, phone: " 12ab " }]);
    expect(phone).toHaveValue(" 12ab ");
    expect(phone.getAttribute("aria-describedby")).toBeTruthy();
    expect(ali.querySelector("[data-saved-phone]")).toHaveTextContent("923004445566");
    expect(mock.state.settings[ids.customerAli]?.phone).toBe("923004445566");
  });
});

describe("Draft options form", () => {
  it("leaves the message language unselected in English and the write button disabled", async () => {
    const user = userEvent.setup();
    open({ lang: "en" });
    const ali = await card(ids.customerAli);
    await user.click(within(ali).getByRole("button", { name: en["reminders.writeReminder"] }));
    const urdu = within(ali).getByRole("radio", { name: en["reminders.form.langUrdu"] });
    const roman = within(ali).getByRole("radio", { name: en["reminders.form.langRoman"] });
    expect(urdu).not.toBeChecked();
    expect(roman).not.toBeChecked();
    expect(within(ali).getByRole("button", { name: en["reminders.form.write"] })).toBeDisabled();
    expect(within(ali).getByRole("checkbox", { name: en["reminders.form.proof"] })).toBeChecked();
    await user.click(roman);
    expect(within(ali).getByRole("button", { name: en["reminders.form.write"] })).toBeEnabled();
    expect(requests("POST", "/reminders/drafts")).toHaveLength(0);
  });

  it("preselects Urdu in the Urdu Language", async () => {
    const user = userEvent.setup();
    open({ lang: "ur" });
    const ali = await card(ids.customerAli);
    await user.click(within(ali).getByRole("button", { name: messages.ur["reminders.writeReminder"] }));
    expect(within(ali).getByRole("radio", { name: messages.ur["reminders.form.langUrdu"] })).toBeChecked();
  });

  it("opens from router state and sends the draft body without shop_name, then opens the draft", async () => {
    const user = userEvent.setup();
    open({ lang: "roman", state: { customerId: ids.customerAli } });
    const ali = await card(ids.customerAli);
    const roman = messages.roman;
    expect(within(ali).getByRole("radio", { name: roman["reminders.form.langRoman"] })).toBeChecked();
    await user.click(within(ali).getByRole("button", { name: roman["reminders.form.write"] }));
    await waitFor(() => expect(screen.getByTestId("probe")).toHaveTextContent(/^\/reminders\/rem-/));
    const posts = requests("POST", "/reminders/drafts");
    expect(posts.map((r) => r.body)).toEqual([
      { customer_id: ids.customerAli, language: "roman_urdu", include_proof_note: true },
    ]);
    const created = mock.state.reminders.find((r) => r.customer_id === ids.customerAli && r.status === "draft");
    expect(screen.getByTestId("probe")).toHaveTextContent(`/reminders/${created?.reminder_id}`);
  });

  it("sends a typed shop name and the unticked proof note, and rejects a shop name over 100 characters", async () => {
    const user = userEvent.setup();
    open();
    const ali = await card(ids.customerAli);
    await user.click(within(ali).getByRole("button", { name: en["reminders.writeReminder"] }));
    const shop = within(ali).getByLabelText(en["reminders.form.shopName"]);
    await user.click(shop);
    await user.paste("x".repeat(101));
    expect(shop).toHaveValue("");
    expect(ali.querySelector("[data-counter]")).toHaveTextContent("0 / 100");
    await user.type(shop, "Ghost Store");
    expect(ali.querySelector("[data-counter]")).toHaveTextContent("11 / 100");
    await user.click(within(ali).getByRole("radio", { name: en["reminders.form.langUrdu"] }));
    await user.click(within(ali).getByRole("checkbox", { name: en["reminders.form.proof"] }));
    await user.click(within(ali).getByRole("button", { name: en["reminders.form.write"] }));
    await waitFor(() => expect(screen.getByTestId("probe")).toBeInTheDocument());
    expect(requests("POST", "/reminders/drafts").map((r) => r.body)).toEqual([
      { customer_id: ids.customerAli, language: "urdu", shop_name: "Ghost Store", include_proof_note: false },
    ]);
  });
});
