/**
 * The single end-to-end test (Requirements 18.9, 18.10, 18.12, 18.17). It runs
 * against the built app on port 3000 and the Mock_Backend on port 8787, both
 * started by `scripts/e2e.mjs`.
 */
import path from "node:path";
import { fileURLToPath } from "node:url";
import { expect, test, type BrowserContext, type Page } from "@playwright/test";
import { messages, translate } from "../src/i18n";
import { rupeeText } from "../src/lib/money";

const FRONTEND_ORIGIN = "http://localhost:3000";
const MOCK_ORIGIN = "http://localhost:8787";
const ALLOWED_ORIGINS = new Set([FRONTEND_ORIGIN, MOCK_ORIGIN]);
const PHOTO = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "../../test_data/page3_english.png");
/** Rows of the Mock_Backend page (tests/mock-backend/data/page.json). */
const ROW_COUNT = 4;
const LOW_AMOUNT_ROW = "row-0001-2";
const CLEAN_ROW = "row-0001-1";
const ur = messages.ur;

/**
 * Request-host guard (Requirement 18.12): records every request of the
 * context and lists each URL whose host is not the Frontend or the
 * Mock_Backend. `data:` URLs reach no host; `blob:` URLs carry their origin.
 */
function guardHosts(context: BrowserContext, seen: string[], offending: string[]): void {
  context.on("request", (request) => {
    const url = request.url();
    seen.push(`${request.method()} ${url}`);
    if (url.startsWith("data:")) return;
    let origin = "null";
    try {
      origin = new URL(url).origin;
    } catch {
      // An unparsable URL is reported as offending.
    }
    if (!ALLOWED_ORIGINS.has(origin)) offending.push(url);
  });
}

interface CardTiming {
  /** Milliseconds from the end of the `POST /pages` response to the moment the cards were ready. */
  elapsedMs: number;
  inkPlays: number;
}

/**
 * Picks the ledger photo, presses "read this page" and measures in the page,
 * with `performance` clocks, the time from the end of the `POST /pages`
 * response until every Page_Card is fully visible (opacity 1) and, when
 * `operable` is set, every proposed card's confirm button is enabled and
 * the Ink_Lift has played and finished.
 */
async function uploadAndTimeCards(page: Page, readLabel: string, opts: { operable: boolean; timeoutMs: number }): Promise<CardTiming> {
  await page.locator('[data-testid="photo-input"]').setInputFiles(PHOTO);
  const read = page.getByRole("button", { name: readLabel, exact: true });
  await expect(read).toBeEnabled();
  const clickAt = await page.evaluate(() => performance.now());
  const uploaded = page.waitForResponse(
    (r) => r.request().method() === "POST" && new URL(r.url()).pathname === "/pages",
  );
  await read.click();
  expect((await uploaded).status()).toBe(201);
  const handle = await page.waitForFunction(
    ({ clickAt, rowCount, operable }) => {
      const entry = performance
        .getEntriesByType("resource")
        .find((e) => e.startTime >= clickAt && new URL(e.name).pathname === "/pages") as PerformanceResourceTiming | undefined;
      if (entry === undefined || entry.responseEnd === 0) return false;
      const section = document.querySelector<HTMLElement>("section[data-ink]");
      if (section === null) return false;
      const plays = Number(section.dataset.inkPlays ?? "0");
      if (operable && (plays < 1 || section.dataset.ink !== "idle")) return false;
      const cards = Array.from(document.querySelectorAll<HTMLElement>("article[data-row-id]"));
      if (cards.length !== rowCount) return false;
      for (const card of cards) {
        const box = card.getBoundingClientRect();
        const style = getComputedStyle(card);
        if (box.width === 0 || box.height === 0 || style.visibility === "hidden" || style.opacity !== "1") return false;
        if (operable && card.dataset.status === "proposed") {
          const confirm = card.querySelector<HTMLButtonElement>("[data-confirm-button]");
          if (confirm === null || confirm.disabled) return false;
        }
      }
      return { elapsedMs: performance.now() - entry.responseEnd, inkPlays: plays };
    },
    { clickAt, rowCount: ROW_COUNT, operable: opts.operable },
    { polling: "raf", timeout: opts.timeoutMs },
  );
  return (await handle.jsonValue()) as CardTiming;
}

test("happy path: Urdu, read a page, review, customers, reminder, question", async ({ page, browser }) => {
  const seen: string[] = [];
  const offending: string[] = [];
  guardHosts(page.context(), seen, offending);
  let reduced: BrowserContext | undefined;
  try {
    // 1. Open the app and choose Urdu.
    await page.goto("/");
    await page.getByRole("button", { name: ur["lang.ur"], exact: true }).click();
    await expect(page.locator("html")).toHaveAttribute("dir", "rtl");
    await expect(page.locator("html")).toHaveAttribute("lang", "ur");
    await expect(page.getByRole("heading", { level: 1, name: ur["shell.title.capture"] })).toBeVisible();

    // 2-3. Pick a ledger photo, read it; cards visible and operable within 2500 ms.
    const timing = await uploadAndTimeCards(page, ur["capture.readPage"], { operable: true, timeoutMs: 10_000 });
    expect(timing.inkPlays, "the Ink_Lift should play once with no-preference motion").toBe(1);
    expect(timing.elapsedMs, `Page_Cards ready ${Math.round(timing.elapsedMs)} ms after the response`).toBeLessThanOrEqual(2500);
    await expect(page).toHaveURL(/\/pages\/page-0001$/);

    // 4. A Lantern_Glow field: acknowledge it, then confirm that row.
    const lowCard = page.locator(`article[data-row-id="${LOW_AMOUNT_ROW}"]`);
    await expect(lowCard.locator('[data-field="amount_paisa"] [data-lantern="glow"]')).toBeVisible();
    await expect(lowCard.locator("[data-lantern-badge]")).toBeVisible();
    await lowCard.locator('[data-ack-button="amount_paisa"]').click();
    await expect(lowCard.locator('[data-field="amount_paisa"] [data-lantern="glow"]')).toHaveCount(0);
    await expect(lowCard.locator("[data-lantern-badge]")).toHaveCount(0);
    await lowCard.locator("[data-confirm-button]").click();
    await expect(lowCard).toHaveAttribute("data-status", "confirmed");

    // Confirm all clearly read rows, through the confirmation step and the total-mismatch acknowledgement.
    await page.locator("[data-confirm-all-button]").click();
    const step = page.locator("[data-confirm-all-step]");
    await expect(step).toBeVisible();
    await step.getByRole("button").first().click();
    const mismatch = page.locator("[data-confirm-all-mismatch]");
    await expect(mismatch).toBeVisible();
    const ackConfirm = mismatch.getByRole("button", { name: translate("ur", "review.confirmAll.ackConfirm"), exact: true });
    await expect(ackConfirm).toBeDisabled();
    await mismatch.getByRole("checkbox").check();
    await ackConfirm.click();
    await expect(page.locator("[data-confirm-all-result]")).toBeVisible();
    await expect(page.locator(`article[data-row-id="${CLEAN_ROW}"]`)).toHaveAttribute("data-status", "confirmed");

    // 5. Customers: the balance in Rupee_Display.
    const balancesResponse = page.waitForResponse(
      (r) => r.request().method() === "GET" && new URL(r.url()).pathname === "/balances",
    );
    await page.getByRole("navigation").getByRole("link", { name: ur["nav.customers"] }).click();
    const balances = (await (await balancesResponse).json()) as { customer_id: string; balance_paisa: number }[];
    const ali = balances.find((b) => b.customer_id === "cust-ali");
    expect(ali, "GET /balances returns Ali").toBeDefined();
    await expect(page.locator('article[data-customer-id="cust-ali"] [data-balance]')).toHaveText(
      rupeeText(ali?.balance_paisa ?? -1, "ur"),
    );

    // 6. Reminder: write a draft, edit it, approve it.
    await page.getByRole("navigation").getByRole("link", { name: ur["nav.reminders"] }).click();
    const candidate = page.locator('[data-candidate="cust-ali"]');
    await candidate.getByRole("button", { name: ur["reminders.writeReminder"], exact: true }).click();
    await candidate.locator('[data-draft-form="cust-ali"]').getByRole("button", { name: ur["reminders.form.write"], exact: true }).click();
    const draft = page.locator('[data-reminder-screen="draft"]');
    await expect(draft).toBeVisible();
    const message = draft.locator("textarea");
    await expect(message).not.toHaveValue("");
    const edited = `${await message.inputValue()} شکریہ۔`;
    await message.fill(edited);
    await expect(draft.locator("[data-unsaved]")).toBeVisible();
    const patched = page.waitForRequest((r) => r.method() === "PATCH" && new URL(r.url()).pathname.startsWith("/reminders/"));
    await draft.locator('[data-action="approve"]').click();
    expect(((await patched).postDataJSON() as { message_text: string }).message_text).toBe(edited);

    // The approved screen with "send on WhatsApp".
    const approved = page.locator('[data-reminder-screen="approved"]');
    await expect(approved).toBeVisible();
    await expect(approved.locator("[data-final-text]")).toContainText("شکریہ۔");
    await expect(approved.getByRole("button", { name: ur["reminders.approved.send"] })).toBeVisible();

    // 7. Ask a text question and see the answer card.
    await page.getByRole("navigation").getByRole("link", { name: ur["nav.ask"] }).click();
    await page.getByLabel(ur["ask.fieldLabel"]).fill("Ali ka kitna udhaar hai?");
    await page.getByRole("button", { name: ur["ask.submit"], exact: true }).click();
    const answer = page.locator('section[aria-labelledby="ask-answer-heading"]');
    await expect(answer).toBeVisible();
    await expect(answer.getByTestId("answer-text")).not.toBeEmpty();

    // 8. The upload step again with Reduced_Motion: cards visible within 100 ms.
    reduced = await browser.newContext({ baseURL: FRONTEND_ORIGIN, locale: "en-US", reducedMotion: "reduce" });
    guardHosts(reduced, seen, offending);
    const quiet = await reduced.newPage();
    await quiet.goto("/");
    const quick = await uploadAndTimeCards(quiet, messages.en["capture.readPage"], { operable: false, timeoutMs: 5_000 });
    process.stdout.write(
      `Page_Cards ready after the response: ${Math.round(timing.elapsedMs)} ms (no-preference), ${Math.round(quick.elapsedMs)} ms (reduce)\n`,
    );
    expect(quick.inkPlays, "Reduced_Motion skips the Ink_Lift").toBe(0);
    expect(quick.elapsedMs, `Page_Cards visible ${Math.round(quick.elapsedMs)} ms after the response`).toBeLessThanOrEqual(100);
  } finally {
    await reduced?.close();
    // 9. Only the Frontend and the Mock_Backend may be contacted.
    expect(offending, `requests to a host other than ${FRONTEND_ORIGIN} and ${MOCK_ORIGIN}`).toEqual([]);
    expect(seen.length).toBeGreaterThan(0);
  }
});
