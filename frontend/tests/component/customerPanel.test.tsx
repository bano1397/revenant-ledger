/**
 * Page Review, task 8.3 (Requirements 10.21 to 10.25): the customer-resolution
 * panel against the Mock_Backend transport.
 */
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it } from "vitest";
import { setTransportProvider } from "../../src/api/registry";
import type { Transport } from "../../src/api/transport";
import { AppRoutes } from "../../src/App";
import { AppShell } from "../../src/components/AppShell";
import { apiBaseUrl } from "../../src/config/env";
import { renderErrorText } from "../../src/i18n/errorCatalog";
import { messages } from "../../src/i18n";
import { DemoProvider } from "../../src/state/DemoProvider";
import { LanguageProvider } from "../../src/state/LanguageProvider";
import { NoticeProvider } from "../../src/state/NoticeProvider";
import { OnlineProvider } from "../../src/state/OnlineProvider";
import { fixtures, ids } from "../mock-backend/fixtures";
import { createMockTransport, type MockTransport } from "../mock-backend/transport";

const en = messages.en;
let mock: MockTransport;
let transport: Transport;
/** JSON bodies of every POST to `/customer`, including those the wrapper failed. */
let customerBodies: unknown[];

beforeEach(() => {
  mock = createMockTransport({ baseUrl: apiBaseUrl() });
  customerBodies = [];
  transport = async (url, init) => {
    if (init.method === "POST" && String(url).endsWith("/customer")) customerBodies.push(JSON.parse(String(init.body)));
    return mock.transport(url, init);
  };
  setTransportProvider(() => transport);
});

afterEach(() => {
  expect(mock.unhandled).toEqual([]);
  setTransportProvider(null);
});

/** Make the next customer POSTs fail with a catalog error, without touching the mock state. */
function failCustomerAction(name: string) {
  const fx = fixtures.errors[name];
  transport = async (url, init) => {
    if (init.method === "POST" && String(url).endsWith("/customer")) {
      customerBodies.push(JSON.parse(String(init.body)));
      return new Response(JSON.stringify(fx.body), { status: fx.status, headers: { "Content-Type": "application/json" } });
    }
    return mock.transport(url, init);
  };
}

function renderReview() {
  return render(
    <LanguageProvider>
      <DemoProvider>
        <OnlineProvider>
          <NoticeProvider>
            <MemoryRouter initialEntries={[`/pages/${ids.page}`]}>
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

const card = (rowId: string) =>
  screen.getAllByRole("article").find((c) => c.dataset.rowId === rowId) as HTMLElement;
const panel = (rowId: string) => card(rowId).querySelector("[data-customer-panel]") as HTMLElement;
const candidates = (rowId: string) => [...panel(rowId).querySelectorAll<HTMLButtonElement>("[data-candidate]")];
const candidate = (rowId: string, customerId: string) =>
  panel(rowId).querySelector(`[data-candidate="${customerId}"]`) as HTMLButtonElement;
const aliasBox = (rowId: string) => within(panel(rowId)).getByRole("checkbox", { name: en["review.customer.rememberSpelling"] });
const mockRow = (rowId: string) => mock.state.page.rows.find((r) => r.row_id === rowId)!;

async function loaded() {
  await waitFor(() => expect(screen.queryAllByRole("article")).toHaveLength(4));
}

describe("unresolved row", () => {
  it("lists every candidate, selects none and sends link only after a tap", async () => {
    const user = userEvent.setup();
    renderReview();
    await loaded();
    expect(panel(ids.rowUnresolved)).toHaveAttribute("data-customer-panel", "unresolved");
    const buttons = candidates(ids.rowUnresolved);
    expect(buttons.map((b) => b.dataset.candidate)).toEqual(["cust-ahmed-khan", "cust-ahmed-ali"]);
    for (const b of buttons) {
      expect(b.className).toMatch(/min-h-12/);
      expect(b.className).toMatch(/min-w-12/);
      expect(b).not.toHaveAttribute("aria-pressed");
      expect(b).toHaveTextContent("Match 90%");
      expect(b).toHaveTextContent(en["review.customer.viaName"]);
    }
    expect(aliasBox(ids.rowUnresolved)).not.toBeChecked();
    expect(customerBodies).toEqual([]);
    expect(mockRow(ids.rowUnresolved).customer_link.link_status).toBe("unresolved");

    await user.click(candidate(ids.rowUnresolved, "cust-ahmed-khan"));
    await waitFor(() => expect(panel(ids.rowUnresolved)).toHaveAttribute("data-customer-panel", "linked"));
    expect(customerBodies).toEqual([{ action: "link", customer_id: "cust-ahmed-khan", save_alias: false }]);
    expect(panel(ids.rowUnresolved)).toHaveTextContent("Ahmed Khan");
    expect(within(panel(ids.rowUnresolved)).getByRole("button", { name: en["review.customer.change"] })).toBeEnabled();
  });

  it("sends save_alias only when ticked, then unticks it; a failure keeps the panel open and the link unchanged", async () => {
    failCustomerAction("CUSTOMER_NOT_FOUND");
    const user = userEvent.setup();
    renderReview();
    await loaded();
    await user.click(aliasBox(ids.rowUnresolved));
    expect(aliasBox(ids.rowUnresolved)).toBeChecked();
    await user.click(candidate(ids.rowUnresolved, "cust-ahmed-ali"));
    const alert = await within(panel(ids.rowUnresolved)).findByRole("alert");
    expect(alert).toHaveTextContent(renderErrorText("CUSTOMER_NOT_FOUND", "en"));
    expect(customerBodies).toEqual([{ action: "link", customer_id: "cust-ahmed-ali", save_alias: true }]);
    expect(aliasBox(ids.rowUnresolved)).not.toBeChecked();
    expect(panel(ids.rowUnresolved)).toHaveAttribute("data-customer-panel", "unresolved");
    expect(candidates(ids.rowUnresolved)).toHaveLength(2);
    // The error is shown by the panel only, not by the card's action area.
    expect(card(ids.rowUnresolved).querySelectorAll("[data-error-code]")).toHaveLength(0);

    // The next request starts unticked again.
    await user.click(candidate(ids.rowUnresolved, "cust-ahmed-ali"));
    await waitFor(() => expect(customerBodies).toHaveLength(2));
    expect(customerBodies[1]).toEqual({ action: "link", customer_id: "cust-ahmed-ali", save_alias: false });
  });
});

describe("create new customer", () => {
  it("prefills proposed_name, is disabled while empty, checks 1..100 characters and sends create_new after the tap", async () => {
    const row = mockRow(ids.rowUnresolved);
    row.fields.customer.current = "Zainab";
    row.match = {
      status: "none",
      candidates: [],
      suggestion: { suggestion: "new_customer", proposed_name: "Zainab" },
    };
    const user = userEvent.setup();
    renderReview();
    await loaded();
    const p = panel(ids.rowUnresolved);
    const input = within(p).getByLabelText(en["review.customer.newName"]);
    const create = p.querySelector("[data-create-button]") as HTMLButtonElement;
    expect(input).toHaveValue("Zainab");
    expect(create).toBeEnabled();
    expect(customerBodies).toEqual([]);

    await user.clear(input);
    expect(create).toBeDisabled();
    await user.type(input, "   ");
    expect(create).toBeDisabled();

    await user.clear(input);
    await user.click(input);
    await user.paste("z".repeat(101));
    await user.click(create);
    expect(p).toHaveTextContent(en["validation.customerName"].replace("{max}", "100"));
    expect(customerBodies).toEqual([]);

    await user.clear(input);
    await user.type(input, "  Zainab Bibi ");
    await user.click(create);
    await waitFor(() => expect(panel(ids.rowUnresolved)).toHaveAttribute("data-customer-panel", "linked"));
    expect(customerBodies).toEqual([{ action: "create_new", name: "Zainab Bibi", save_alias: false }]);
    expect(panel(ids.rowUnresolved)).toHaveTextContent("Zainab Bibi");
  });
});

describe("linked row", () => {
  it("shows the linked name with change; change searches by name and links only after a tap", async () => {
    const user = userEvent.setup();
    renderReview();
    await loaded();
    const p = panel(ids.rowClean);
    expect(p).toHaveAttribute("data-customer-panel", "linked");
    expect(p).toHaveTextContent("Ali Raza");
    expect(p.querySelectorAll("[data-candidate]")).toHaveLength(0);

    await user.click(within(p).getByRole("button", { name: en["review.customer.change"] }));
    const search = within(p).getByLabelText(en["review.customer.searchLabel"]);
    expect(search).toHaveValue("Ali Raza");
    await user.clear(search);
    await user.type(search, "Ahmed");
    await user.click(within(p).getByRole("button", { name: en["review.customer.search"] }));
    await waitFor(() => expect(candidates(ids.rowClean)).toHaveLength(2));
    const lookup = mock.state.log.filter((r) => r.path.endsWith("/customer-matches") && !r.path.includes("/rows/"));
    expect(lookup.map((r) => r.query.name)).toEqual(["Ahmed"]);
    expect(customerBodies).toEqual([]);

    await user.click(candidate(ids.rowClean, "cust-ahmed-ali"));
    await waitFor(() => expect(panel(ids.rowClean)).toHaveTextContent("Ahmed Ali"));
    expect(customerBodies).toEqual([{ action: "link", customer_id: "cust-ahmed-ali", save_alias: false }]);
    expect(panel(ids.rowClean).querySelectorAll("[data-candidate]")).toHaveLength(0);
  });

  it("a failed change keeps the old link and the search open with the catalog message", async () => {
    failCustomerAction("CUSTOMER_NOT_FOUND");
    const user = userEvent.setup();
    renderReview();
    await loaded();
    const p = panel(ids.rowClean);
    await user.click(within(p).getByRole("button", { name: en["review.customer.change"] }));
    await user.click(within(p).getByRole("button", { name: en["review.customer.search"] }));
    await waitFor(() => expect(candidates(ids.rowClean)).toHaveLength(1));
    await user.click(candidate(ids.rowClean, "cust-ali"));
    const alert = await within(p).findByRole("alert");
    expect(alert).toHaveTextContent(renderErrorText("CUSTOMER_NOT_FOUND", "en"));
    expect(p.querySelector("[data-customer-linked]")).toHaveAttribute("data-customer-linked", "cust-ali");
    expect(candidates(ids.rowClean)).toHaveLength(1);
    expect(mockRow(ids.rowClean).customer_link).toEqual({
      customer_id: "cust-ali",
      customer_name: "Ali Raza",
      link_status: "auto_exact",
    });
  });
});
