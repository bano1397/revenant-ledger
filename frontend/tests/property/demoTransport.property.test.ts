// Feature: haunted-ui, Property 34: Demo responses keep the live shapes
import fc from "fast-check";
import { describe, expect, it } from "vitest";
import { z, type ZodType } from "zod";
import * as S from "../../src/api/schemas";
import { DEFAULT_API_URL } from "../../src/config/env";
import rawFixture from "../../src/demo/fixtures/demo-fixture.json";
import { createDemoStore, type DemoStore } from "../../src/demo/demoStore";
import { createDemoTransport } from "../../src/demo/demoTransport";
import { paisaProblems, validateFixture, type DemoFixture } from "../../src/demo/validateFixture";

function loadFixture(): DemoFixture {
  const result = validateFixture(rawFixture);
  if (!result.ok) throw new Error(result.problems.join("\n"));
  return result.fixture;
}

const fx = loadFixture();
const PAGE = fx.page.page_id;
const rowIds = [...fx.rows.map((r) => r.row_id), "no-such-row"];
const customerIds = [...fx.customers.map((c) => c.id), "no-such-customer"];

/** One request; `reminder` steps pick a reminder id from the store at send time. */
interface Step {
  method: "GET" | "POST" | "PATCH" | "PUT";
  path: (store: DemoStore) => string;
  body?: unknown;
  /** The schema the live API_Client uses for this endpoint; `"png"` for image bytes. */
  schema: ZodType | "png";
}

const reminderId = (pick: number) => (store: DemoStore) => {
  const ids = [...store.getState().reminders.map((r) => r.reminder_id), "no-such-reminder"];
  return ids[pick % ids.length];
};

const isoDate = fc
  .record({ m: fc.integer({ min: 1, max: 12 }), d: fc.integer({ min: 1, max: 28 }) })
  .map(({ m, d }) => `2025-${String(m).padStart(2, "0")}-${String(d).padStart(2, "0")}`);

const patchBody = fc.oneof(
  fc.record({ date: fc.oneof(isoDate, fc.constant("kal")) }),
  fc.record({ customer: fc.constantFrom("Hamza", "Ayesha", "Imran", "Zainab", " ") }),
  fc.record({ item: fc.constantFrom("rice", "چائے", "") }),
  fc.record({ amount_paisa: fc.oneof(fc.integer({ min: -5, max: 999_999_999_999 }), fc.constant(12.5)) }),
  fc.record({ type: fc.constantFrom("udhaar", "jama", "credit") }),
  fc.constant({}),
);

const rowStep = (sub: string, method: Step["method"], schema: ZodType | "png", body?: fc.Arbitrary<unknown>) =>
  fc.tuple(fc.constantFrom(...rowIds), body ?? fc.constant(undefined)).map(
    ([rowId, b]): Step => ({ method, path: () => `/pages/${PAGE}/rows/${rowId}${sub}`, body: b, schema }),
  );

const reminderStep = (sub: string, method: Step["method"], body?: fc.Arbitrary<unknown>) =>
  fc.tuple(fc.nat(), body ?? fc.constant(undefined)).map(
    ([pick, b]): Step => ({ method, path: (s) => `/reminders/${reminderId(pick)(s)}${sub}`, body: b, schema: S.Reminder }),
  );

const customerStep = (sub: string, method: Step["method"], schema: ZodType, body?: fc.Arbitrary<unknown>) =>
  fc.tuple(fc.constantFrom(...customerIds), body ?? fc.constant(undefined)).map(
    ([id, b]): Step => ({ method, path: () => `/customers/${id}${sub}`, body: b, schema }),
  );

const fixed = (method: Step["method"], path: string, schema: ZodType | "png", body?: unknown): fc.Arbitrary<Step> =>
  fc.constant({ method, path: () => path, body, schema });

const step: fc.Arbitrary<Step> = fc.oneof(
  // Page Review writes
  rowStep("", "PATCH", S.RowEditResponse, patchBody),
  rowStep("/confirm", "POST", S.PageRow),
  rowStep("/reject", "POST", S.PageRow),
  rowStep("/restore", "POST", S.PageRow),
  rowStep(
    "/customer",
    "POST",
    S.CustomerActionResponse,
    fc.oneof(
      fc.record({ action: fc.constant("link"), customer_id: fc.constantFrom(...customerIds), save_alias: fc.boolean() }),
      fc.record({ action: fc.constant("create_new"), name: fc.constantFrom("Zainab", "Hamza", "  "), save_alias: fc.boolean() }),
      fc.record({ action: fc.constant("create_new"), save_alias: fc.boolean() }),
    ),
  ),
  fc.boolean().map((ack): Step => ({
    method: "POST",
    path: () => `/pages/${PAGE}/confirm-all`,
    body: ack ? { acknowledge_total_mismatch: true } : {},
    schema: S.ConfirmAllResponse,
  })),
  // Reminders writes
  fc
    .record({
      customer_id: fc.constantFrom(...customerIds),
      language: fc.constantFrom("urdu", "roman_urdu", "english"),
      include_proof_note: fc.boolean(),
      shop_name: fc.option(fc.constantFrom("Ali Store", "  "), { nil: undefined }),
    })
    .map((b): Step => ({ method: "POST", path: () => "/reminders/drafts", body: b, schema: S.Reminder })),
  reminderStep("", "PATCH", fc.record({ message_text: fc.constantFrom("Salam", "", "ادھار یاد دہانی") })),
  reminderStep("/discard", "POST"),
  reminderStep("/approve", "POST"),
  customerStep(
    "/reminder-settings",
    "PUT",
    S.ReminderSettings,
    fc.record({ do_not_remind: fc.boolean(), phone: fc.constantFrom("0300 1234567", "12", null) }),
  ),
  fc.constantFrom("Zainab", " ").map((name): Step => ({ method: "POST", path: () => "/customers", body: { name }, schema: S.Customer })),
  customerStep("", "PATCH", S.Customer, fc.record({ name: fc.constantFrom("Hamza Bhai", "") })),
  // Reads
  fixed("GET", `/pages/${PAGE}`, S.Page),
  fixed("GET", "/pages?status=ready_for_review", S.paginated(S.Page)),
  fixed("GET", `/pages/${PAGE}/rows?limit=200&offset=0`, S.paginated(S.PageRow)),
  rowStep("", "GET", S.PageRow),
  rowStep("/customer-matches", "GET", S.MatchResult),
  rowStep("/crop", "GET", "png"),
  fixed("GET", `/pages/${PAGE}/image`, "png"),
  fixed("GET", "/customer-matches?name=Hamza", S.MatchResult),
  fixed("GET", "/customers", z.array(S.Customer)),
  customerStep("", "GET", S.Customer),
  customerStep("/reminder-settings", "GET", S.ReminderSettings),
  customerStep("/audit", "GET", z.array(S.AuditRecord)),
  fixed("GET", "/balances", z.array(S.Balance)),
  fc.constantFrom(...customerIds).map((id): Step => ({ method: "GET", path: () => `/balances/${id}`, schema: S.Balance })),
  fc.constantFrom(...customerIds).map((id): Step => ({
    method: "GET",
    path: () => `/entries?customer_id=${id}&status=confirmed`,
    schema: z.array(S.Entry),
  })),
  fc
    .tuple(fc.integer({ min: 0, max: 13 }), fc.option(fc.constantFrom(...customerIds), { nil: undefined }))
    .map(([month, id]): Step => ({
      method: "GET",
      path: () => `/summary?year=2025&month=${month}${id === undefined ? "" : `&customer_id=${id}`}`,
      schema: S.MonthlySummary,
    })),
  fixed("GET", "/reminders/candidates", S.paginated(S.Candidate)),
  fc.constantFrom("draft", "approved", "sent").map((status): Step => ({
    method: "GET",
    path: () => `/reminders?status=${status}&limit=20`,
    schema: S.paginated(S.Reminder),
  })),
  reminderStep("", "GET"),
  fc.nat().map((pick): Step => ({ method: "GET", path: (s) => `/reminders/${reminderId(pick)(s)}/proof`, schema: "png" })),
);

async function send(transport: ReturnType<typeof createDemoTransport>, store: DemoStore, s: Step) {
  const init: RequestInit = { method: s.method };
  if (s.body !== undefined) {
    init.body = JSON.stringify(s.body);
    init.headers = { "Content-Type": "application/json" };
  }
  const res = await transport(DEFAULT_API_URL + s.path(store), init);
  if (!res.ok) {
    const body = JSON.parse(await res.text()) as Record<string, unknown>;
    expect(res.status).toBeGreaterThanOrEqual(400);
    expect(typeof body.error_code).toBe("string");
    expect(typeof body.message).toBe("string");
    return;
  }
  if (s.schema === "png") {
    expect(res.headers.get("Content-Type")).toBe("image/png");
    expect((await res.arrayBuffer()).byteLength).toBeGreaterThan(0);
    return;
  }
  const json = JSON.parse(await res.text()) as unknown;
  const parsed = s.schema.safeParse(json);
  expect(parsed.success, `${s.method} ${s.path(store)}: ${parsed.error?.message ?? ""}`).toBe(true);
  expect(paisaProblems(json)).toEqual([]);
}

describe("Feature: haunted-ui, Property 34: Demo responses keep the live shapes", () => {
  /** **Validates: Requirements 20.5, 20.20** */
  it("every 2xx parses with the live schema and safe-integer paisa; every error has error_code and message", async () => {
    await fc.assert(
      fc.asyncProperty(fc.array(step, { minLength: 1, maxLength: 25 }), async (steps) => {
        const store = createDemoStore(fx);
        const transport = createDemoTransport(store, fx, { baseUrl: DEFAULT_API_URL });
        for (const s of steps) await send(transport, store, s);
      }),
      { numRuns: 120 },
    );
  });
});
