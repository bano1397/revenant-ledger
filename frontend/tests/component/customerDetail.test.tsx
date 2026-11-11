import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it } from "vitest";
import { MemoryRouter, Route, Routes, useLocation } from "react-router-dom";
import { setTransportProvider } from "../../src/api/registry";
import type { Entry, MonthlySummary } from "../../src/api/schemas";
import { CustomerDetail } from "../../src/features/customers/CustomerDetail";
import { currentMonth } from "../../src/features/customers/MonthSummary";
import { monthKey, recentMonths } from "../../src/features/customers/months";
import { messages } from "../../src/i18n";
import { DemoProvider } from "../../src/state/DemoProvider";
import { LanguageProvider } from "../../src/state/LanguageProvider";
import { NoticeProvider } from "../../src/state/NoticeProvider";
import { OnlineProvider } from "../../src/state/OnlineProvider";
import { fixtures, ids } from "../mock-backend/fixtures";
import { createMockTransport, type MockTransport } from "../mock-backend/transport";

const en = messages.en;
let mock: MockTransport;

beforeEach(() => {
  localStorage.setItem("gk.lang", "en");
  mock = createMockTransport();
  setTransportProvider(() => mock.transport);
});

afterEach(() => {
  expect(mock.unhandled).toEqual([]);
  setTransportProvider(null);
});

function ReminderProbe() {
  const location = useLocation();
  return <p data-testid="reminders-state">{JSON.stringify(location.state)}</p>;
}

function renderDetail(customerId: string = ids.customerAli) {
  return render(
    <LanguageProvider>
      <DemoProvider>
        <OnlineProvider>
          <NoticeProvider>
            <MemoryRouter initialEntries={[`/customers/${customerId}`]}>
              <Routes>
                <Route path="/customers/:customerId" element={<CustomerDetail />} />
                <Route path="/customers" element={<p>customers list</p>} />
                <Route path="/reminders" element={<ReminderProbe />} />
              </Routes>
            </MemoryRouter>
          </NoticeProvider>
        </OnlineProvider>
      </DemoProvider>
    </LanguageProvider>,
  );
}

const requests = (method: string, path: string) =>
  mock.state.log.filter((r) => r.method === method && r.path === path);

const heading = () => screen.findByRole("heading", { level: 1, name: "Ali Raza" });

const entry = (id: string, date: string, paisa: number, notes: string | null): Entry => ({
  ...(fixtures.entries.find((e) => e.id === "entry-01") as Entry),
  id,
  entry_date: date,
  amount_paisa: paisa,
  notes,
});

describe("Customer detail", () => {
  it("shows the Backend balance and the confirmed entries in Backend order", async () => {
    // Deliberately not in date order: the screen must not re-sort.
    mock.state.queued.push({
      method: "GET",
      path: "/entries",
      response: {
        status: 200,
        json: [entry("e-late", "2025-11-01", 30000, "late"), entry("e-early", "2025-09-01", 10000, "early")],
      },
    });
    renderDetail();
    await heading();
    const list = await screen.findByRole("list", { name: en["customers.entriesTitle"] });
    const order = Array.from(list.querySelectorAll("li[data-entry-id]")).map((li) => li.getAttribute("data-entry-id"));
    expect(order).toEqual(["e-late", "e-early"]);
    expect(within(list).getByText("late")).toBeInTheDocument();
    expect(requests("GET", "/entries")[0]?.query).toEqual({ customer_id: ids.customerAli, status: "confirmed" });
    expect(requests("GET", `/balances/${ids.customerAli}`)).toHaveLength(1);
    expect(screen.getAllByRole("heading", { level: 1 })).toHaveLength(1);
  });

  it("rejects an empty name without a request, keeps the old name on failure, and shows the new name on success", async () => {
    const user = userEvent.setup();
    renderDetail();
    await heading();
    const input = screen.getByLabelText(en["customers.renameLabel"]);
    const save = screen.getByRole("button", { name: en["customers.renameButton"] });

    await user.type(input, "   ");
    await user.click(save);
    expect(await screen.findByText("The name must have 1 to 100 characters.")).toBeInTheDocument();
    expect(requests("PATCH", `/customers/${ids.customerAli}`)).toHaveLength(0);

    await user.clear(input);
    await user.type(input, "  Ali Bhai  ");
    mock.state.queued.push({
      method: "PATCH",
      path: `/customers/${ids.customerAli}`,
      response: { status: 500, json: { error_code: "INTERNAL_ERROR", message: "boom" } },
    });
    await user.click(save);
    await waitFor(() => expect(document.querySelector('[data-error-code="INTERNAL_ERROR"]')).not.toBeNull());
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("Ali Raza");
    expect(input).toHaveValue("  Ali Bhai  ");
    expect(requests("PATCH", `/customers/${ids.customerAli}`)[0]?.body).toEqual({ name: "Ali Bhai" });

    await user.click(save);
    expect(await screen.findByRole("heading", { level: 1, name: "Ali Bhai" })).toBeInTheDocument();
    expect(input).toHaveValue("");
  });

  it("shows customer and entry history read-only", async () => {
    const user = userEvent.setup();
    renderDetail();
    await heading();
    await user.click(screen.getByRole("button", { name: en["customers.historyShow"] }));
    const history = await screen.findByRole("list", { name: en["customers.historyListLabel"] });
    await waitFor(() => expect(history.querySelectorAll("li[data-audit-id]").length).toBe(4));
    expect(within(history).getByText(en["customers.audit.action.customer.create"])).toBeInTheDocument();
    expect(within(history).getAllByText(en["customers.audit.actor.shopkeeper"]).length).toBe(4);
    expect(within(history).queryAllByRole("button")).toHaveLength(0);
    expect(within(history).queryAllByRole("textbox")).toHaveLength(0);

    const entries = await screen.findByRole("list", { name: en["customers.entriesTitle"] });
    const first = entries.querySelector('li[data-entry-id="entry-01"]') as HTMLElement;
    await user.click(within(first).getByRole("button", { name: en["customers.entryHistoryShow"] }));
    const entryHistory = await within(first).findByRole("list", { name: en["customers.entryHistoryListLabel"] });
    await waitFor(() => expect(entryHistory.querySelectorAll("li[data-audit-id]").length).toBe(2));
    expect(within(entryHistory).queryAllByRole("button")).toHaveLength(0);
    expect(requests("GET", "/entries/entry-01/audit")).toHaveLength(1);
  });

  it("offers 12 valid months, defaults to the current one, and shows totals from /summary", async () => {
    const user = userEvent.setup();
    const months = recentMonths(currentMonth());
    const summary = (m: (typeof months)[number], udhaar: number): MonthlySummary => ({
      year: m.year,
      month: m.month,
      customer_id: ids.customerAli,
      udhaar_total_paisa: udhaar,
      jama_total_paisa: 12300,
      net_change_paisa: 45600,
      total_outstanding_paisa: 78900,
    });
    mock.state.queued.push(
      { method: "GET", path: "/summary", response: { status: 200, json: summary(months[0]!, 111100) } },
      { method: "GET", path: "/summary", response: { status: 200, json: summary(months[1]!, 222200) } },
    );
    renderDetail();
    await heading();
    const select = screen.getByLabelText(en["customers.monthLabel"]) as HTMLSelectElement;
    expect(select.options).toHaveLength(12);
    expect(select.value).toBe(monthKey(months[0]!));
    for (const opt of Array.from(select.options)) expect(opt.value).toMatch(/^\d{4}-(0[1-9]|1[0-2])$/);
    expect(await screen.findByText("Rs. 1,111")).toBeInTheDocument();
    expect(screen.getByText("Rs. 789")).toBeInTheDocument();

    await user.selectOptions(select, monthKey(months[1]!));
    expect(await screen.findByText("Rs. 2,222")).toBeInTheDocument();
    const queries = requests("GET", "/summary").map((r) => r.query);
    expect(queries).toEqual([
      { year: String(months[0]!.year), month: String(months[0]!.month), customer_id: ids.customerAli },
      { year: String(months[1]!.year), month: String(months[1]!.month), customer_id: ids.customerAli },
    ]);
  });

  it("embeds the reminder settings and sends the customer id to /reminders", async () => {
    const user = userEvent.setup();
    renderDetail();
    await heading();
    await waitFor(() => expect(requests("GET", `/customers/${ids.customerAli}/reminder-settings`)).toHaveLength(1));
    await user.click(screen.getByRole("button", { name: en["customers.sendReminder"] }));
    expect(await screen.findByTestId("reminders-state")).toHaveTextContent(
      JSON.stringify({ customerId: ids.customerAli }),
    );
  });

  it("shows not found with a way back to /customers", async () => {
    const user = userEvent.setup();
    renderDetail("cust-missing");
    expect(await screen.findByRole("heading", { level: 1, name: en["customers.notFound.title"] })).toBeInTheDocument();
    await user.click(screen.getByRole("link", { name: en["customers.notFound.back"] }));
    expect(await screen.findByText("customers list")).toBeInTheDocument();
  });
});
