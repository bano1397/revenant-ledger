/**
 * Page Review, task 8.2 (Requirements 10.10 to 10.20, 10.33, 10.34, 11,
 * 3.17, 3.18, 3.26): Lantern_Glow, "this is right", editing, the AckStep,
 * confirm / reject / restore and notices, against the Mock_Backend transport.
 */
import { act, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it } from "vitest";
import { setTransportProvider } from "../../src/api/registry";
import type { Transport } from "../../src/api/transport";
import { AppRoutes } from "../../src/App";
import { AppShell } from "../../src/components/AppShell";
import { apiBaseUrl } from "../../src/config/env";
import { GLOW_ANIMATION_CLASS } from "../../src/features/review/LanternField";
import { renderErrorText } from "../../src/i18n/errorCatalog";
import { messages } from "../../src/i18n";
import { DemoProvider } from "../../src/state/DemoProvider";
import { LanguageProvider } from "../../src/state/LanguageProvider";
import { NoticeProvider } from "../../src/state/NoticeProvider";
import { OnlineProvider } from "../../src/state/OnlineProvider";
import { copy, fixtures, ids } from "../mock-backend/fixtures";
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
});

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
const fieldOf = (rowId: string, field: string) => card(rowId).querySelector(`[data-field="${field}"] dd`) as HTMLElement;
const lanternOf = (rowId: string, field: string) => fieldOf(rowId, field).querySelector("[data-lantern]");
const mutations = () => mock.state.log.filter((r) => r.method !== "GET");
const mockRow = (rowId: string) => mock.state.page.rows.find((r) => r.row_id === rowId)!;
const confirmButton = (rowId: string) => card(rowId).querySelector("[data-confirm-button]") as HTMLButtonElement | null;

async function loaded() {
  await waitFor(() => expect(screen.queryAllByRole("article")).toHaveLength(4));
}

describe("Lantern_Glow", () => {
  it("glows a low field with icon and text, digits unchanged; medium is a steady outline", async () => {
    mockRow(ids.rowClean).fields.date.confidence = "medium";
    renderReview();
    await loaded();
    const glow = lanternOf(ids.rowLowAmount, "amount_paisa") as HTMLElement;
    expect(glow).toHaveAttribute("data-lantern", "glow");
    expect(glow).toHaveTextContent(en["field.checkThis"]);
    expect(glow.querySelector('[data-lantern-ring]')?.className).toContain(GLOW_ANIMATION_CLASS);
    expect([...glow.querySelectorAll("[data-digit-group]")].map((n) => n.textContent)).toEqual(["1,200"]);
    expect(glow).toHaveTextContent("Rs. 1,200");
    expect(glow.innerHTML).not.toMatch(/opacity|blur/);
    // The unclear item glows and still reads only "unclear".
    const unclear = lanternOf(ids.rowUnclear, "item") as HTMLElement;
    expect(unclear).toHaveAttribute("data-lantern-reason", "unclear");
    expect(unclear).toHaveTextContent(en["field.unclear"]);
    // Medium: steady outline, "please check", no pulse.
    const check = lanternOf(ids.rowClean, "date") as HTMLElement;
    expect(check).toHaveAttribute("data-lantern", "check");
    expect(check).toHaveTextContent(en["field.pleaseCheck"]);
    expect(check.innerHTML).not.toContain(GLOW_ANIMATION_CLASS);
    expect(lanternOf(ids.rowClean, "amount_paisa")).toBeNull();
    expect(confirmButton(ids.rowLowAmount)?.querySelector("[data-lantern-badge]")).toHaveAttribute("data-lantern-badge", "1");
    expect(confirmButton(ids.rowClean)?.querySelector("[data-lantern-badge]")).toBeNull();
  });

  it("'this is right' clears the glow and sends 0 requests; the unclear field has no such button", async () => {
    const user = userEvent.setup();
    renderReview();
    await loaded();
    const before = mock.state.log.length;
    await user.click(within(card(ids.rowLowAmount)).getByRole("button", { name: "This is right: Amount" }));
    expect(lanternOf(ids.rowLowAmount, "amount_paisa")).toBeNull();
    expect(fieldOf(ids.rowLowAmount, "amount_paisa")).toHaveTextContent("Rs. 1,200");
    expect(confirmButton(ids.rowLowAmount)?.querySelector("[data-lantern-badge]")).toBeNull();
    expect(mock.state.log.length).toBe(before);
    expect(within(card(ids.rowUnclear)).queryByRole("button", { name: /This is right/ })).toBeNull();
  });

  it("shows the glow again after a reload, because acknowledgements are not stored", async () => {
    const user = userEvent.setup();
    const first = renderReview();
    await loaded();
    await user.click(within(card(ids.rowLowAmount)).getByRole("button", { name: "This is right: Amount" }));
    expect(lanternOf(ids.rowLowAmount, "amount_paisa")).toBeNull();
    first.unmount();
    renderReview();
    await loaded();
    expect(lanternOf(ids.rowLowAmount, "amount_paisa")).toHaveAttribute("data-lantern", "glow");
  });

  it("under Reduced_Motion the glow is static with the same icon and text", async () => {
    const win = window as unknown as { matchMedia?: unknown };
    const original = win.matchMedia;
    win.matchMedia = () => ({ matches: true, addEventListener: () => {}, removeEventListener: () => {} });
    try {
      renderReview();
      await loaded();
      const glow = lanternOf(ids.rowLowAmount, "amount_paisa") as HTMLElement;
      expect(glow).toHaveAttribute("data-lantern", "glow");
      expect(glow).toHaveTextContent(en["field.checkThis"]);
      expect(document.querySelectorAll(`.${GLOW_ANIMATION_CLASS}`)).toHaveLength(0);
      expect(document.body.innerHTML).not.toMatch(/animate-/);
    } finally {
      if (original === undefined) delete win.matchMedia;
      else win.matchMedia = original;
    }
  });
});

describe("editing a field", () => {
  it("sends a PATCH with only the edited field and replaces the card with the returned row", async () => {
    const user = userEvent.setup();
    renderReview();
    await loaded();
    await user.click(within(card(ids.rowLowAmount)).getByRole("button", { name: "Edit: Amount" }));
    const input = within(card(ids.rowLowAmount)).getByLabelText(en["review.field.amount_paisa"]);
    expect(input).toHaveFocus();
    expect(input).toHaveValue("1200");
    await user.clear(input);
    await user.type(input, "1250.50");
    await user.click(within(card(ids.rowLowAmount)).getByRole("button", { name: "Save: Amount" }));
    await waitFor(() => expect(fieldOf(ids.rowLowAmount, "amount_paisa")).toHaveTextContent("Rs. 1,250.50"));
    const patches = mutations().filter((r) => r.method === "PATCH");
    expect(patches).toHaveLength(1);
    expect(patches[0].path).toBe(`/pages/${ids.page}/rows/${ids.rowLowAmount}`);
    expect(patches[0].body).toEqual({ amount_paisa: 125_050 });
    expect(card(ids.rowLowAmount).querySelector("[data-editor]")).toBeNull();
    expect(lanternOf(ids.rowLowAmount, "amount_paisa")).toBeNull();
  });

  it("chooses udhaar or jama with two buttons and sends only `type`", async () => {
    const user = userEvent.setup();
    renderReview();
    await loaded();
    await user.click(within(card(ids.rowClean)).getByRole("button", { name: "Edit: Type" }));
    const jama = within(card(ids.rowClean)).getByRole("button", { name: en["entryType.jama"] });
    expect(within(card(ids.rowClean)).getByRole("button", { name: en["entryType.udhaar"] })).toHaveAttribute("aria-pressed", "true");
    await user.click(jama);
    await user.click(within(card(ids.rowClean)).getByRole("button", { name: "Save: Type" }));
    await waitFor(() => expect(fieldOf(ids.rowClean, "type")).toHaveTextContent(en["entryType.jama"]));
    expect(mutations().map((r) => r.body)).toEqual([{ type: "jama" }]);
  });

  it("a failed edit keeps the glow, the typed text and the stored row, with the catalog message", async () => {
    mockRow(ids.rowLowAmount).fields.date.confidence = "low";
    const user = userEvent.setup();
    renderReview();
    await loaded();
    await user.click(within(card(ids.rowLowAmount)).getByRole("button", { name: "Edit: Date" }));
    const input = within(card(ids.rowLowAmount)).getByLabelText(en["review.field.date"]);
    await user.clear(input);
    await user.type(input, "kal");
    await user.click(within(card(ids.rowLowAmount)).getByRole("button", { name: "Save: Date" }));
    const message = renderErrorText("INVALID_DATE_FORMAT", "en");
    await waitFor(() => expect(card(ids.rowLowAmount)).toHaveTextContent(message));
    expect(card(ids.rowLowAmount)).toHaveTextContent(en["review.editor.notSaved"]);
    expect(input).toHaveValue("kal");
    expect(lanternOf(ids.rowLowAmount, "date")).toHaveAttribute("data-lantern", "glow");
    expect(fieldOf(ids.rowLowAmount, "date")).toHaveTextContent("18 November 2025");
    expect(mutations()).toHaveLength(1);
  });

  it("shows a CORRECTION_LOG_FAILED notice from a 200 PATCH until it is dismissed", async () => {
    transport = async (url, init) => {
      const response = await mock.transport(url, init);
      if (init.method !== "PATCH") return response;
      const body = (await response.json()) as Record<string, unknown>;
      body.notices = [copy(fixtures.notices.CORRECTION_LOG_FAILED)];
      return new Response(JSON.stringify(body), { status: 200, headers: { "Content-Type": "application/json" } });
    };
    const user = userEvent.setup();
    renderReview();
    await loaded();
    await user.click(within(card(ids.rowClean)).getByRole("button", { name: "Edit: Item" }));
    const input = within(card(ids.rowClean)).getByLabelText(en["review.field.item"]);
    await user.clear(input);
    await user.type(input, "doodh 3 kg");
    await user.click(within(card(ids.rowClean)).getByRole("button", { name: "Save: Item" }));
    const notice = await waitFor(() => {
      const el = document.querySelector('[data-notice-code="CORRECTION_LOG_FAILED"]');
      expect(el).not.toBeNull();
      return el as HTMLElement;
    });
    expect(within(notice).getByRole("status")).toHaveTextContent(renderErrorText("CORRECTION_LOG_FAILED", "en"));
    expect(fieldOf(ids.rowClean, "item")).toHaveTextContent("doodh 3 kg");
    await act(async () => {
      await new Promise((r) => setTimeout(r, 50));
    });
    expect(document.querySelector('[data-notice-code="CORRECTION_LOG_FAILED"]')).not.toBeNull();
    await user.click(within(notice).getByRole("button", { name: en["notice.dismiss"] }));
    expect(document.querySelector('[data-notice-code="CORRECTION_LOG_FAILED"]')).toBeNull();
  });
});

describe("confirm, reject and restore", () => {
  it("sends confirm only after the tap and then hides edit and confirm", async () => {
    const user = userEvent.setup();
    renderReview();
    await loaded();
    expect(card(ids.rowClean)).toHaveTextContent(en["review.undoNotAvailable"]);
    await act(async () => {
      await new Promise((r) => setTimeout(r, 50));
    });
    expect(mutations()).toEqual([]);
    await user.click(confirmButton(ids.rowClean) as HTMLButtonElement);
    await waitFor(() => expect(card(ids.rowClean)).toHaveAttribute("data-status", "confirmed"));
    expect(mutations().map((r) => `${r.method} ${r.path}`)).toEqual([
      `POST /pages/${ids.page}/rows/${ids.rowClean}/confirm`,
    ]);
    expect(confirmButton(ids.rowClean)).toBeNull();
    expect(card(ids.rowClean).querySelector("[data-edit-button]")).toBeNull();
    expect(within(card(ids.rowClean)).queryByRole("button", { name: en["review.reject"] })).toBeNull();
  });

  it("confirm with a glowing field opens the AckStep and sends nothing until it is acknowledged", async () => {
    const user = userEvent.setup();
    renderReview();
    await loaded();
    await user.click(confirmButton(ids.rowLowAmount) as HTMLButtonElement);
    const step = card(ids.rowLowAmount).querySelector("[data-ack-step]") as HTMLElement;
    expect(step).not.toBeNull();
    expect(step.querySelectorAll("[data-ack-field]")).toHaveLength(1);
    const stepConfirm = within(step).getByRole("button", { name: en["review.confirm"] });
    expect(stepConfirm).toBeDisabled();
    expect(mutations()).toEqual([]);
    await user.click(within(step).getByRole("button", { name: "This is right: Amount" }));
    expect(step.querySelector('[data-ack-field="amount_paisa"]')).toHaveAttribute("data-ack-done", "true");
    expect(mutations()).toEqual([]);
    await user.click(stepConfirm);
    await waitFor(() => expect(card(ids.rowLowAmount)).toHaveAttribute("data-status", "confirmed"));
    expect(mutations().map((r) => r.path)).toEqual([`/pages/${ids.page}/rows/${ids.rowLowAmount}/confirm`]);
  });

  it("an unclear field in the AckStep can only be edited", async () => {
    const user = userEvent.setup();
    renderReview();
    await loaded();
    await user.click(confirmButton(ids.rowUnclear) as HTMLButtonElement);
    const step = card(ids.rowUnclear).querySelector("[data-ack-step]") as HTMLElement;
    expect(within(step).queryByRole("button", { name: /This is right/ })).toBeNull();
    expect(within(step).getByRole("button", { name: en["review.confirm"] })).toBeDisabled();
    await user.click(within(step).getByRole("button", { name: "Edit: Item" }));
    const input = within(card(ids.rowUnclear)).getByLabelText(en["review.field.item"]);
    expect(input).toHaveValue("");
    expect(input).toHaveFocus();
    await user.type(input, "ghee");
    await user.click(within(card(ids.rowUnclear)).getByRole("button", { name: "Save: Item" }));
    await waitFor(() => expect(within(step).getByRole("button", { name: en["review.confirm"] })).toBeEnabled());
    expect(mutations().map((r) => r.method)).toEqual(["PATCH"]);
  });

  it("ROW_INCOMPLETE opens the editor of every missing field and keeps the row proposed", async () => {
    const row = mockRow(ids.rowClean);
    row.fields.date.current = null;
    row.fields.type.current = null;
    const user = userEvent.setup();
    renderReview();
    await loaded();
    await user.click(confirmButton(ids.rowClean) as HTMLButtonElement);
    await waitFor(() => expect(card(ids.rowClean).querySelector('[data-editor="date"]')).not.toBeNull());
    expect(card(ids.rowClean).querySelector('[data-editor="type"]')).not.toBeNull();
    expect(within(card(ids.rowClean)).getByLabelText(en["review.field.date"])).toHaveFocus();
    expect(within(card(ids.rowClean)).getByRole("alert")).toHaveTextContent(renderErrorText("ROW_INCOMPLETE", "en"));
    expect(card(ids.rowClean)).toHaveAttribute("data-status", "proposed");
    expect(mutations()).toHaveLength(1);
  });

  it("DUPLICATE_ENTRY offers only reject; reject then restore replace the card", async () => {
    mock.state.entries.push({
      ...copy(mock.state.entries[0]),
      id: "entry-dup",
      amount_paisa: 45_000,
      entry_date: "2025-11-18",
      entry_type: "udhaar",
      customer_id: mockRow(ids.rowClean).customer_link.customer_id as string,
      status: "confirmed",
      deleted: false,
    });
    const user = userEvent.setup();
    renderReview();
    await loaded();
    await user.click(confirmButton(ids.rowClean) as HTMLButtonElement);
    await waitFor(() => expect(within(card(ids.rowClean)).getByRole("alert")).toHaveTextContent(renderErrorText("DUPLICATE_ENTRY", "en")));
    const actions = card(ids.rowClean).querySelector("[data-row-actions]") as HTMLElement;
    expect(within(actions).getAllByRole("button").map((b) => b.getAttribute("data-action"))).toEqual(["reject_row"]);
    expect(confirmButton(ids.rowClean)).toBeNull();
    expect(card(ids.rowClean).querySelector("[data-edit-button]")).toBeNull();
    await user.click(within(actions).getByRole("button", { name: en["errorScreen.rejectRow"] }));
    await waitFor(() => expect(card(ids.rowClean)).toHaveAttribute("data-status", "rejected"));
    expect(card(ids.rowClean).querySelector("[data-error-code]")).toBeNull();
    await user.click(within(card(ids.rowClean)).getByRole("button", { name: en["review.restore"] }));
    await waitFor(() => expect(card(ids.rowClean)).toHaveAttribute("data-status", "proposed"));
    expect(mutations().map((r) => r.path.split("/").pop())).toEqual(["confirm", "reject", "restore"]);
  });
});
