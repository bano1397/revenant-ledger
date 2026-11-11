/**
 * Page Review, task 8.4 (Requirements 3.25, 10.26 to 10.31, 17.9): confirm-all,
 * page arithmetic, the finished state and the unsaved-edit guard, against the
 * Mock_Backend transport inside a data router (as the App uses).
 */
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { createMemoryRouter, RouterProvider } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it } from "vitest";
import { setTransportProvider } from "../../src/api/registry";
import { AppRoutes } from "../../src/App";
import { AppShell } from "../../src/components/AppShell";
import { apiBaseUrl } from "../../src/config/env";
import { renderErrorText } from "../../src/i18n/errorCatalog";
import { messages } from "../../src/i18n";
import { DemoProvider } from "../../src/state/DemoProvider";
import { LanguageProvider } from "../../src/state/LanguageProvider";
import { NoticeProvider } from "../../src/state/NoticeProvider";
import { OnlineProvider } from "../../src/state/OnlineProvider";
import { ids } from "../mock-backend/fixtures";
import { createMockTransport, type MockTransport } from "../mock-backend/transport";

const en = messages.en;
let mock: MockTransport;

beforeEach(() => {
  mock = createMockTransport({ baseUrl: apiBaseUrl() });
  setTransportProvider(() => mock.transport);
});
afterEach(() => {
  expect(mock.unhandled).toEqual([]);
  setTransportProvider(null);
});

function renderReview() {
  const router = createMemoryRouter(
    [{ path: "*", element: <AppShell><AppRoutes /></AppShell> }],
    { initialEntries: [`/pages/${ids.page}`] },
  );
  render(
    <LanguageProvider>
      <DemoProvider>
        <OnlineProvider>
          <NoticeProvider>
            <RouterProvider router={router} />
          </NoticeProvider>
        </OnlineProvider>
      </DemoProvider>
    </LanguageProvider>,
  );
  return router;
}

const card = (rowId: string) =>
  screen.getAllByRole("article").find((c) => c.dataset.rowId === rowId) as HTMLElement;
const confirmAllPosts = () => mock.state.log.filter((r) => r.method === "POST" && r.path.endsWith("/confirm-all"));
const mockRow = (rowId: string) => mock.state.page.rows.find((r) => r.row_id === rowId)!;
const confirmAllButton = () => screen.getByRole("button", { name: /Confirm all clearly read lines/ });

async function loaded() {
  await waitFor(() => expect(screen.queryAllByRole("article")).toHaveLength(4));
}

describe("confirm-all", () => {
  it("shows the eligible count and asks before sending anything", async () => {
    const user = userEvent.setup();
    renderReview();
    await loaded();
    expect(confirmAllButton()).toHaveAccessibleName("Confirm all clearly read lines (1)");
    expect(confirmAllButton()).toBeEnabled();
    await user.click(confirmAllButton());
    expect(screen.getByText("Confirm 1 clearly read lines?")).toBeInTheDocument();
    expect(confirmAllPosts()).toHaveLength(0);
    await user.click(screen.getByRole("button", { name: en["review.confirmAll.cancel"] }));
    expect(confirmAllPosts()).toHaveLength(0);
    expect(confirmAllButton()).toBeInTheDocument();
  });

  it("disables the button with text when no line is eligible", async () => {
    mockRow(ids.rowClean).fields.amount_paisa.confidence = "medium";
    renderReview();
    await loaded();
    expect(confirmAllButton()).toBeDisabled();
    expect(screen.getByText(en["review.confirmAll.none"])).toBeInTheDocument();
  });

  it("shows the page arithmetic with a warning when the totals differ", async () => {
    renderReview();
    await loaded();
    const panel = document.querySelector("[data-arithmetic]") as HTMLElement;
    expect(panel).toHaveTextContent(en["review.arithmetic.title"]);
    expect(panel.querySelector("svg")).not.toBeNull();
    expect(panel).toHaveTextContent(`${en["review.arithmetic.written"]}Rs. 2,300`);
    expect(panel).toHaveTextContent(`${en["review.arithmetic.computed"]}Rs. 2,200`);
    expect(panel).toHaveTextContent(`${en["review.arithmetic.difference"]}Rs. 100`);
  });

  it("needs the ticked acknowledgement on a total mismatch, then lists confirmed and skipped lines", async () => {
    const user = userEvent.setup();
    renderReview();
    await loaded();
    await user.click(confirmAllButton());
    await user.click(screen.getByRole("button", { name: "Yes, confirm 1 lines" }));
    const alert = await waitFor(() => document.querySelector("[data-confirm-all-mismatch]") as HTMLElement);
    expect(alert).toHaveTextContent(renderErrorText("TOTAL_MISMATCH_UNACKNOWLEDGED", "en"));
    expect(alert).toHaveTextContent("Rs. 100");
    const box = within(alert).getByRole("checkbox", { name: en["review.confirmAll.ackLabel"] });
    expect(box).not.toBeChecked();
    const go = within(alert).getByRole("button", { name: en["review.confirmAll.ackConfirm"] });
    expect(go).toBeDisabled();
    expect(confirmAllPosts().map((r) => r.body)).toEqual([{}]);
    await user.click(box);
    await user.click(go);
    const result = await waitFor(() => document.querySelector("[data-confirm-all-result]") as HTMLElement);
    expect(confirmAllPosts().map((r) => r.body)).toEqual([{}, { acknowledge_total_mismatch: true }]);
    expect(result).toHaveTextContent("1 lines confirmed.");
    const skipped = [...result.querySelectorAll("li")].map((li) => li.textContent);
    expect(skipped).toEqual([
      `Line 2: ${renderErrorText("LOW_CONFIDENCE", "en")}`,
      `Line 3: ${renderErrorText("UNCLEAR_FIELD", "en")}`,
      `Line 4: ${renderErrorText("CUSTOMER_UNRESOLVED", "en")}`,
    ]);
    // Rows and page were reloaded from the Backend.
    await waitFor(() => expect(card(ids.rowClean)).toHaveAttribute("data-status", "confirmed"));
    for (const id of [ids.rowLowAmount, ids.rowUnclear, ids.rowUnresolved])
      expect(card(id)).toHaveAttribute("data-status", "proposed");
    expect(confirmAllButton()).toBeDisabled();
  });

  it("shows the finished state with row counts once the page is reviewed", async () => {
    for (const id of [ids.rowLowAmount, ids.rowUnclear, ids.rowUnresolved]) mockRow(id).status = "rejected";
    mock.state.page.arithmetic = { ...mock.state.page.arithmetic!, mismatch: false };
    const user = userEvent.setup();
    const router = renderReview();
    await loaded();
    expect(document.querySelector("[data-arithmetic]")).toBeNull();
    await user.click(confirmAllButton());
    await user.click(screen.getByRole("button", { name: "Yes, confirm 1 lines" }));
    const finished = await waitFor(() => document.querySelector("[data-page-finished]") as HTMLElement);
    expect(finished).toHaveTextContent(en["review.finished.title"]);
    expect(finished).toHaveTextContent("1 lines confirmed, 3 lines rejected.");
    expect(screen.queryByRole("button", { name: /Confirm all clearly read lines/ })).toBeNull();
    await user.click(within(finished).getByRole("button", { name: en["review.finished.customers"] }));
    await waitFor(() => expect(router.state.location.pathname).toBe("/customers"));
  });
});

describe("unsaved-edit guard", () => {
  it("asks before leaving with a typed edit; staying keeps the text, leaving goes", async () => {
    const user = userEvent.setup();
    const router = renderReview();
    await loaded();
    await user.click(within(card(ids.rowLowAmount)).getByRole("button", { name: "Edit: Amount" }));
    const input = within(card(ids.rowLowAmount)).getByLabelText(en["review.field.amount_paisa"]);
    await user.clear(input);
    await user.type(input, "1300");

    const unload = new Event("beforeunload", { cancelable: true });
    window.dispatchEvent(unload);
    expect(unload.defaultPrevented).toBe(true);

    const nav = screen.getAllByRole("link", { name: en["nav.customers"] })[0];
    await user.click(nav);
    const prompt = await screen.findByRole("alertdialog");
    expect(prompt).toHaveTextContent(en["review.leave.body"]);
    expect(within(prompt).getByRole("button", { name: en["review.leave.stay"] })).toHaveFocus();
    await user.click(within(prompt).getByRole("button", { name: en["review.leave.stay"] }));
    expect(screen.queryByRole("alertdialog")).toBeNull();
    expect(router.state.location.pathname).toBe(`/pages/${ids.page}`);
    expect(within(card(ids.rowLowAmount)).getByLabelText(en["review.field.amount_paisa"])).toHaveValue("1300");

    await user.click(nav);
    await user.click(within(await screen.findByRole("alertdialog")).getByRole("button", { name: en["review.leave.leave"] }));
    await waitFor(() => expect(router.state.location.pathname).toBe("/customers"));
    const after = new Event("beforeunload", { cancelable: true });
    window.dispatchEvent(after);
    expect(after.defaultPrevented).toBe(false);
  });

  it("does not ask when nothing is typed", async () => {
    const user = userEvent.setup();
    const router = renderReview();
    await loaded();
    await user.click(screen.getAllByRole("link", { name: en["nav.customers"] })[0]);
    await waitFor(() => expect(router.state.location.pathname).toBe("/customers"));
    expect(screen.queryByRole("alertdialog")).toBeNull();
  });
});
