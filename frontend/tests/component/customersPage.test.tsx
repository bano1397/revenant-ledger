import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it } from "vitest";
import { setTransportProvider } from "../../src/api/registry";
import type { Balance } from "../../src/api/schemas";
import { CustomersPage } from "../../src/features/customers/CustomersPage";
import { messages } from "../../src/i18n";
import { DemoProvider } from "../../src/state/DemoProvider";
import { LanguageProvider } from "../../src/state/LanguageProvider";
import { NoticeProvider } from "../../src/state/NoticeProvider";
import { OnlineProvider } from "../../src/state/OnlineProvider";
import { MemoryRouter, Route, Routes } from "react-router-dom";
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

function renderPage() {
  return render(
    <LanguageProvider>
      <DemoProvider>
        <OnlineProvider>
          <NoticeProvider>
            <MemoryRouter initialEntries={["/customers"]}>
              <Routes>
                <Route path="/customers" element={<CustomersPage />} />
                <Route path="/" element={<p>scan screen</p>} />
              </Routes>
            </MemoryRouter>
          </NoticeProvider>
        </OnlineProvider>
      </DemoProvider>
    </LanguageProvider>,
  );
}

const balance = (id: string, name: string, paisa: number): Balance => ({
  customer_id: id,
  customer_name: name,
  balance_paisa: paisa,
  is_advance: paisa < 0,
  days_overdue: paisa > 0 ? 5 : 0,
  oldest_unpaid_date: paisa > 0 ? "2025-11-15" : null,
});

function queueBalances(items: Balance[] | { status: number; json: unknown }) {
  const response = Array.isArray(items) ? { status: 200, json: items } : items;
  mock.state.queued.push({ method: "GET", path: "/balances", response });
}

const serverError = { status: 500, json: { error_code: "INTERNAL_ERROR", message: "boom" } };

async function cards(): Promise<HTMLElement[]> {
  return waitFor(() => {
    const list = screen.getByRole("list", { name: en["customers.listLabel"] });
    const articles = Array.from(list.querySelectorAll("article"));
    expect(articles.length).toBeGreaterThan(0);
    return articles;
  });
}

const names = (articles: HTMLElement[]) => articles.map((a) => a.querySelector("a span")?.textContent);
const requests = (method: string, path: string) =>
  mock.state.log.filter((r) => r.method === method && r.path === path);

describe("Customers screen", () => {
  it("keeps the Backend order and links each card to its detail", async () => {
    queueBalances([balance("c-z", "Zara", 100), balance("c-a", "Asad", 300), balance("c-m", "Mona", 200)]);
    renderPage();
    const list = await cards();
    expect(names(list)).toEqual(["Zara", "Asad", "Mona"]);
    expect(within(list[0]).getByRole("link")).toHaveAttribute("href", "/customers/c-z");
    expect(screen.getAllByRole("heading", { level: 1 })).toHaveLength(1);
  });

  it("shows advance, nothing due, and omits overdue when the date is null", async () => {
    renderPage();
    const list = await cards();
    const byId = (id: string) => list.find((a) => a.dataset.customerId === id) as HTMLElement;
    const ali = byId(ids.customerAli);
    expect(ali).toHaveTextContent("66 days overdue");
    expect(ali).toHaveTextContent("Rs. 1,000");
    const farah = byId(ids.customerAdvance);
    expect(farah.querySelector('[data-balance="advance"]')).not.toBeNull();
    expect(farah).toHaveTextContent(`Rs. 50${en["components.advance"]}`);
    expect(farah).not.toHaveTextContent("-");
    expect(farah.querySelector('[data-status="overdue"]')).toBeNull();
    const usman = byId(ids.customerZero);
    expect(usman).toHaveTextContent(en["customers.nothingDue"]);
    expect(usman.querySelector('[data-status="overdue"]')).toBeNull();
  });

  it("filters the loaded cards on the device and never calls the Backend", async () => {
    const user = userEvent.setup();
    renderPage();
    const all = names(await cards());
    const sent = mock.state.log.length;
    const search = screen.getByRole("searchbox", { name: en["customers.searchLabel"] });
    await user.type(search, "  AHMED ");
    expect(names(await cards())).toEqual(["Ahmed Khan", "Ahmed Ali"]);
    await user.clear(search);
    expect(names(await cards())).toEqual(all);
    await user.type(search, "nobody");
    expect(screen.getByText(en["customers.noMatch"])).toBeInTheDocument();
    expect(screen.queryByText(en["customers.moreHint"])).toBeNull();
    expect(mock.state.log.length).toBe(sent);
  });

  it("rejects an empty or too long name inline and sends nothing", async () => {
    const user = userEvent.setup();
    renderPage();
    await cards();
    const input = screen.getByRole("textbox", { name: en["customers.addLabel"] });
    const add = screen.getByRole("button", { name: en["customers.addButton"] });
    await user.type(input, "   ");
    await user.click(add);
    const rule = en["validation.customerName"].replace("{max}", "100");
    expect(screen.getByText(rule)).toBeInTheDocument();
    const long = "x".repeat(101);
    await user.clear(input);
    await user.type(input, long);
    await user.click(add);
    expect(screen.getByText(rule)).toBeInTheDocument();
    expect(input).toHaveValue(long);
    expect(requests("POST", "/customers")).toHaveLength(0);
  });

  it("adds a trimmed name, clears the input and shows the new card", async () => {
    const user = userEvent.setup();
    renderPage();
    await cards();
    const input = screen.getByRole("textbox", { name: en["customers.addLabel"] });
    await user.type(input, "  Zainab Bibi  ");
    await user.click(screen.getByRole("button", { name: en["customers.addButton"] }));
    await screen.findByText(en["customers.added"].replace("{name}", "Zainab Bibi"));
    expect(requests("POST", "/customers").map((r) => r.body)).toEqual([{ name: "Zainab Bibi" }]);
    expect(input).toHaveValue("");
    await waitFor(async () => expect(names(await cards())).toContain("Zainab Bibi"));
  });

  it("keeps the typed name and the loaded cards when a request fails, and retries", async () => {
    const user = userEvent.setup();
    renderPage();
    const before = names(await cards());
    mock.state.queued.push({ method: "POST", path: "/customers", response: serverError });
    const input = screen.getByRole("textbox", { name: en["customers.addLabel"] });
    await user.type(input, "Zainab");
    await user.click(screen.getByRole("button", { name: en["customers.addButton"] }));
    const retry = await screen.findByRole("button", { name: en["errorScreen.retry"] });
    expect(input).toHaveValue("Zainab");
    expect(names(await cards())).toEqual(before);

    queueBalances(serverError);
    await user.click(retry);
    await screen.findByText(en["customers.added"].replace("{name}", "Zainab"));
    expect(requests("POST", "/customers")).toHaveLength(2);
    await screen.findByRole("button", { name: en["errorScreen.retry"] });
    expect(names(await cards())).toEqual(before);
  });

  it("retries a failed list load once per press", async () => {
    const user = userEvent.setup();
    queueBalances(serverError);
    renderPage();
    await user.click(await screen.findByRole("button", { name: en["errorScreen.retry"] }));
    expect((await cards()).length).toBe(fixtures.balances.length);
    expect(requests("GET", "/balances")).toHaveLength(2);
  });

  it("appends 50 more cards per show more and hides the button at the end", async () => {
    const user = userEvent.setup();
    queueBalances(Array.from({ length: 120 }, (_, i) => balance(`c-${i}`, `Customer ${i}`, 100 + i)));
    renderPage();
    expect(await cards()).toHaveLength(50);
    const more = screen.getByRole("button", { name: en["action.showMore"] });
    await user.click(more);
    const after = await cards();
    expect(after).toHaveLength(100);
    expect(names(after)[50]).toBe("Customer 50");
    await user.click(more);
    expect(await cards()).toHaveLength(120);
    expect(screen.queryByRole("button", { name: en["action.showMore"] })).toBeNull();
    expect(requests("GET", "/balances")).toHaveLength(1);
  });

  it("shows the empty state with a scan button", async () => {
    const user = userEvent.setup();
    queueBalances([]);
    renderPage();
    await user.click(await screen.findByRole("button", { name: en["customers.scanFirst"] }));
    expect(screen.getByText("scan screen")).toBeInTheDocument();
  });

  it("shows the month summary from /summary for the current month", async () => {
    renderPage();
    await cards();
    const now = new Date();
    const req = requests("GET", "/summary")[0];
    expect(req?.query).toEqual({ year: String(now.getFullYear()), month: String(now.getMonth() + 1) });
    const total = await screen.findByText(en["customers.summaryOutstanding"]);
    expect(total.nextElementSibling?.textContent).not.toBe("");
  });
});
