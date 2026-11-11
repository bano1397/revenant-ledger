/**
 * Audit report view on the Reports screen (Requirements 15.12 to 15.17),
 * against the Mock_Backend transport.
 */
import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it } from "vitest";
import { setTransportProvider } from "../../src/api/registry";
import { apiBaseUrl } from "../../src/config/env";
import { setSessionImportId } from "../../src/features/reports/importSession";
import { messages } from "../../src/i18n";
import { renderErrorText } from "../../src/i18n/errorCatalog";
import { rupeeText } from "../../src/lib/money";
import { openAt } from "../helpers/renderApp";
import { errorResponse, type MockResponse } from "../mock-backend/handler";
import { createMockTransport, type MockTransport } from "../mock-backend/transport";

const en = messages.en;
const IMPORT_ID = "import-0001";
const PAGE = "page-0101";
const NA = en["common.notAvailable"];

let mock: MockTransport;
let sent: string[];
let override: ((path: string, init: RequestInit) => Promise<Response> | undefined) | undefined;

beforeEach(() => {
  mock = createMockTransport({ baseUrl: apiBaseUrl() });
  sent = [];
  override = undefined;
  setSessionImportId(IMPORT_ID);
  setTransportProvider(() => (url, init) => {
    const u = new URL(url);
    sent.push(`${(init.method ?? "GET").toUpperCase()} ${u.pathname}${u.search}`);
    return override?.(u.pathname, init) ?? mock.transport(url, init);
  });
});

afterEach(() => {
  expect(mock.unhandled).toEqual([]);
  setTransportProvider(null);
  setSessionImportId(null);
  window.history.pushState({}, "", "/");
});

function respond(res: MockResponse): Promise<Response> {
  return Promise.resolve(
    new Response(JSON.stringify(res.json), { status: res.status, headers: { "Content-Type": "application/json" } }),
  );
}

async function openReport(pageId = PAGE) {
  openAt("/reports");
  return waitFor(() => {
    const el = document.querySelector<HTMLElement>(`[data-audit-page="${pageId}"]`);
    expect(el).not.toBeNull();
    return el as HTMLElement;
  });
}

const figure = (root: HTMLElement, field: string) =>
  root.querySelector(`[data-field="${field}"] dd`)?.textContent ?? null;

describe("audit report view", () => {
  it("shows nulls as 'not available', never zero, and loads only read pages", async () => {
    const report = await openReport();
    expect(within(report).getByText(en["reports.totals.no_written_total"])).toBeInTheDocument();
    expect(report.querySelector("[data-totals-status] [data-icon='info']")).not.toBeNull();
    for (const field of ["written_total_paisa", "difference_paisa", "reference_date"]) {
      expect(figure(report, field)).toBe(NA);
      expect(figure(report, field)).not.toBe(rupeeText(0, "en"));
    }
    expect(figure(report, "computed_total_paisa")).toBe(rupeeText(125000, "en"));
    const gap = report.querySelector<HTMLElement>("[data-gap='rashid']")!;
    expect(figure(gap, "last_jama_date")).toBe(NA);
    expect(figure(gap, "outstanding_paisa")).toBe(rupeeText(75000, "en"));
    expect(within(report).getByRole("button", { name: "Open page 1, line 2" })).toBeInTheDocument();
    // page-0102 is pending_read: no report is requested for it.
    expect(sent.filter((s) => s.includes("/audit-report"))).toEqual([`GET /pages/${PAGE}/audit-report`]);
  });

  it("handles empty gap and duplicate lists", async () => {
    mock.state.auditReport = { ...mock.state.auditReport, suspicious_gaps: [], duplicate_lines: [] };
    const report = await openReport();
    expect(within(report).getByText(en["reports.gapsEmpty"])).toBeInTheDocument();
    expect(within(report).getByText(en["reports.dupesEmpty"])).toBeInTheDocument();
    expect(report.querySelector("[data-gap], [data-duplicate]")).toBeNull();
  });

  it("shows the REPORT_NOT_AVAILABLE message and no figures", async () => {
    mock.state.importRecord.pages[1].status = "ready_for_review";
    openAt("/reports");
    const text = renderErrorText("REPORT_NOT_AVAILABLE", "en");
    const msg = await screen.findByText(text);
    const article = msg.closest("article")!;
    expect(within(article).getByRole("heading", { name: "Report for page 2" })).toBeInTheDocument();
    expect(article.querySelector("[data-field], [data-totals-status], [data-section]")).toBeNull();
  });

  it("refresh sends the ISO reference_date and replaces the shown reports", async () => {
    let report = await openReport();
    mock.state.auditReport = {
      ...mock.state.auditReport,
      totals: { ...mock.state.auditReport.totals, written_total_paisa: 130000, difference_paisa: 5000, status: "mismatch" },
    };
    fireEvent.change(screen.getByLabelText(en["reports.referenceDate"]), { target: { value: "2025-11-01" } });
    fireEvent.click(screen.getByRole("button", { name: en["reports.refresh"] }));
    await waitFor(() => {
      report = document.querySelector<HTMLElement>(`[data-audit-page="${PAGE}"]`)!;
      expect(figure(report, "written_total_paisa")).toBe(rupeeText(130000, "en"));
    });
    expect(sent).toContain(`POST /imports/${IMPORT_ID}/audit-reports?reference_date=2025-11-01`);
    expect(figure(report, "difference_paisa")).toBe(rupeeText(5000, "en"));
    expect(figure(report, "reference_date")).toBe("2025-11-01");
    expect(within(report).getByText(en["reports.totals.mismatch"])).toBeInTheDocument();
  });

  it("refresh failure shows an error and keeps the old reports", async () => {
    const report = await openReport();
    override = (path, init) =>
      init.method === "POST" && path.endsWith("/audit-reports") ? respond(errorResponse("INTERNAL_ERROR")) : undefined;
    fireEvent.click(screen.getByRole("button", { name: en["reports.refresh"] }));
    const alert = await screen.findByText(en["reports.refreshFailed"]);
    expect(alert.closest("[role='alert']")).not.toBeNull();
    expect(sent).toContain(`POST /imports/${IMPORT_ID}/audit-reports`);
    expect(report.isConnected).toBe(true);
    expect(figure(report, "written_total_paisa")).toBe(NA);
    expect(figure(report, "computed_total_paisa")).toBe(rupeeText(125000, "en"));
  });

  it("an occurrence opens the Page Review on that row", async () => {
    const report = await openReport();
    fireEvent.click(within(report).getByRole("button", { name: "Open page 1, line 5" }));
    await waitFor(() => expect(window.location.pathname).toBe(`/pages/${PAGE}`));
    expect((window.history.state as { usr?: { scrollToRowId?: string } }).usr?.scrollToRowId).toBe("row-0101-5");
  });
});
