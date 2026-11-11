/**
 * Error_Screen, NoticeBanner and ReadAloudButton (Requirements 3.5 to 3.28,
 * 6.2, 6.7, 6.10, 18.4). Errors are built from the recorded Backend bodies
 * of the Mock_Backend through `normaliseError`, so the screen sees what the
 * API_Client would give it.
 */
import { act, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { pages } from "../../src/api/endpoints";
import { ApiError, networkError, normaliseError, type ApiErrorFields } from "../../src/api/errors";
import { setTransportProvider } from "../../src/api/registry";
import { ErrorScreen } from "../../src/components/ErrorScreen";
import { NoticeBanner } from "../../src/components/NoticeBanner";
import { ReadAloudButton } from "../../src/components/ReadAloudButton";
import { apiBaseUrl } from "../../src/config/env";
import type { Language } from "../../src/i18n";
import type { ErrorAction } from "../../src/i18n/errorActions";
import { REQUIRED_ERROR_CODES } from "../../src/i18n/errorCatalog";
import { rupeeText } from "../../src/lib/money";
import { LanguageProvider } from "../../src/state/LanguageProvider";
import { STORAGE_KEYS } from "../../src/state/storage";
import { useSpeechOutput } from "../../src/state/useSpeechOutput";
import { fixtures } from "../mock-backend/fixtures";
import { createMockTransport, type MockTransport } from "../mock-backend/transport";

/** The ApiError the client would build for the recorded Backend error `code`. */
function recorded(code: string, extra: Record<string, unknown> = {}): ApiError {
  const fx = fixtures.errors[code];
  if (fx === undefined) throw new Error(`no fixture for ${code}`);
  return normaliseError(fx.status, JSON.stringify({ ...fx.body, ...extra }), fx.headers?.["Retry-After"] ?? null);
}

function withoutRetryAfter(err: ApiError): ApiError {
  const fields: ApiErrorFields = { ...err, message: err.message };
  delete fields.retry_after_seconds;
  return new ApiError(fields);
}

function show(error: ApiErrorFields, lang: Language = "en", onAction: (a: ErrorAction) => void = vi.fn()) {
  localStorage.setItem(STORAGE_KEYS.lang, lang);
  const view = render(
    <LanguageProvider>
      <ErrorScreen error={error} screen="capture" onAction={onAction} />
    </LanguageProvider>,
  );
  return { ...view, onAction };
}

const buttonNames = () => screen.queryAllByRole("button").map((b) => b.textContent);
const alertText = () => screen.getByRole("alert").textContent ?? "";

let mock: MockTransport;
beforeEach(() => {
  mock = createMockTransport({ baseUrl: apiBaseUrl() });
  setTransportProvider(() => mock.transport);
});
afterEach(() => {
  vi.useRealTimers();
  expect(mock.unhandled).toEqual([]);
  setTransportProvider(null);
});

describe("ErrorScreen: reader waits (3.9, 3.10)", () => {
  it("counts down from retry_after_seconds, keeps read again enabled, and reads the error's page_id", async () => {
    vi.useFakeTimers();
    const err = recorded("READER_BUSY");
    expect(err.page_id).toBe("page-0001");
    let request: Promise<unknown> | undefined;
    show(err, "en", (a) => {
      if (a.kind === "read_again") request = pages.readPage(a.pageId);
    });
    expect(alertText()).toContain("Your photo is safe.");
    const timer = screen.getByRole("timer");
    expect(timer).toHaveTextContent("60 seconds");
    act(() => vi.advanceTimersByTime(1000));
    expect(timer).toHaveTextContent("59 seconds");
    const readAgain = screen.getByRole("button", { name: "Read again" });
    expect(readAgain).toBeEnabled();
    act(() => vi.advanceTimersByTime(59_000));
    expect(screen.getByRole("timer")).toHaveTextContent("You can read again now.");
    vi.useRealTimers();
    expect(mock.state.log).toHaveLength(0);
    fireEvent.click(readAgain);
    await request;
    expect(mock.state.log.map((r) => `${r.method} ${r.path}`)).toEqual(["POST /pages/page-0001/read"]);
  });

  it.each(["READER_RATE_LIMITED", "READER_TIMEOUT", "READER_UNREACHABLE"])(
    "%s offers read again with the page_id and no countdown when retry_after_seconds is absent",
    (code) => {
      const onAction = vi.fn();
      show(withoutRetryAfter(recorded(code)), "en", onAction);
      expect(alertText()).toContain("Your photo is safe.");
      expect(screen.queryByRole("timer")).toBeNull();
      fireEvent.click(screen.getByRole("button", { name: "Read again" }));
      expect(onAction).toHaveBeenCalledWith({ kind: "read_again", pageId: "page-0001" });
    },
  );
});

describe("ErrorScreen: reader failures (3.11, 3.12)", () => {
  it.each(["READER_MODEL_UNAVAILABLE", "READER_INVALID_RESPONSE", "READER_NOT_CONFIGURED"])(
    "%s says the photo is safe and offers read again",
    (code) => {
      show(recorded(code));
      expect(alertText()).toContain("Your photo is safe.");
      expect(screen.getByRole("button", { name: "Read again" })).toBeEnabled();
    },
  );

  it("READER_TOO_MANY_ROWS offers a half-page photo and no read again", () => {
    const { onAction } = show(recorded("READER_TOO_MANY_ROWS"));
    expect(alertText()).toContain("Your photo is safe.");
    expect(screen.queryByRole("button", { name: "Read again" })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Take a new photo of half the page" }));
    expect(onAction).toHaveBeenCalledWith({ kind: "new_photo", variant: "half_page" });
  });
});

describe("ErrorScreen: page codes (3.13 to 3.16)", () => {
  it("PAGE_ALREADY_UPLOADED opens the page, and uploads a duplicate only after a press", () => {
    const { onAction } = show(recorded("PAGE_ALREADY_UPLOADED"));
    expect(onAction).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: "Open this page" }));
    expect(onAction).toHaveBeenLastCalledWith({ kind: "open_page", pageId: "page-0001" });
    fireEvent.click(screen.getByRole("button", { name: "Upload this photo again anyway" }));
    expect(onAction).toHaveBeenLastCalledWith({ kind: "upload_duplicate" });
    expect(onAction).toHaveBeenCalledTimes(2);
  });

  it("PAGE_READ_IN_PROGRESS offers check again and PAGE_ALREADY_READ opens the review", () => {
    const first = show(recorded("PAGE_READ_IN_PROGRESS"));
    expect(buttonNames()).toEqual(["Check again"]);
    first.unmount();
    const { onAction } = show(recorded("PAGE_ALREADY_READ"));
    fireEvent.click(screen.getByRole("button", { name: "Open the page review" }));
    expect(onAction).toHaveBeenCalledWith({ kind: "open_review", pageId: "page-0001" });
  });

  it.each(["IMAGE_TOO_LARGE", "IMAGE_EMPTY", "IMAGE_UNSUPPORTED_FORMAT", "IMAGE_UNDECODABLE"])(
    "%s offers take another photo",
    (code) => {
      const { onAction } = show(recorded(code));
      expect(buttonNames()).toEqual(["Take another photo"]);
      fireEvent.click(screen.getByRole("button", { name: "Take another photo" }));
      expect(onAction).toHaveBeenCalledWith({ kind: "new_photo", variant: "any" });
      if (code === "IMAGE_TOO_LARGE") expect(alertText()).toContain("10 MB");
    },
  );
});

describe("ErrorScreen: reminder codes (3.19 to 3.21)", () => {
  it("REMINDER_STALE shows the current balance in Rupee_Display and offers a new draft", () => {
    const err = recorded("REMINDER_STALE");
    expect(err.balance_paisa).toBe(70000);
    const { onAction } = show(err);
    expect(alertText()).toContain(rupeeText(70000, "en"));
    fireEvent.click(screen.getByRole("button", { name: "Discard and make a new draft" }));
    expect(onAction).toHaveBeenCalledWith({ kind: "discard_and_redraft" });
  });

  it("DRAFT_ALREADY_OPEN opens that draft", () => {
    const { onAction } = show(recorded("DRAFT_ALREADY_OPEN"));
    fireEvent.click(screen.getByRole("button", { name: "Open the draft" }));
    expect(onAction).toHaveBeenCalledWith({ kind: "open_draft", reminderId: "rem-0002" });
  });

  it.each(["CUSTOMER_DO_NOT_REMIND", "NO_BALANCE_DUE", "REMINDER_NOT_DRAFT", "PROOF_NOT_AVAILABLE"])(
    "%s explains the block in one short sentence and offers only back",
    (code) => {
      for (const lang of ["roman", "ur"] as const) {
        const view = show(recorded(code), lang);
        expect(alertText().length).toBeGreaterThan(0);
        expect(alertText().length).toBeLessThanOrEqual(140);
        expect(screen.getAllByRole("button")).toHaveLength(1);
        view.unmount();
      }
      const { onAction } = show(recorded(code));
      expect(alertText().length).toBeLessThanOrEqual(140);
      expect(buttonNames()).toEqual(["Go back"]);
      fireEvent.click(screen.getByRole("button", { name: "Go back" }));
      expect(onAction).toHaveBeenCalledWith({ kind: "back" });
    },
  );
});

describe("ErrorScreen: network and server errors (3.22 to 3.24)", () => {
  it("NETWORK_ERROR says nothing was lost and repeats the action once per press", () => {
    const { onAction, rerender } = show(networkError());
    expect(alertText()).toContain("cannot reach the ledger server");
    expect(alertText()).toContain("Nothing was lost");
    fireEvent.click(screen.getByRole("button", { name: "Try again" }));
    expect(onAction).toHaveBeenCalledTimes(1);
    rerender(
      <LanguageProvider>
        <ErrorScreen error={networkError()} screen="capture" onAction={onAction} />
      </LanguageProvider>,
    );
    fireEvent.click(screen.getByRole("button", { name: "Try again" }));
    expect(onAction).toHaveBeenCalledTimes(2);
    expect(onAction).toHaveBeenLastCalledWith({ kind: "retry" });
  });

  it("INTERNAL_ERROR and HTTP_ERROR 5xx say the server had a problem and offer try again", () => {
    const first = show(recorded("INTERNAL_ERROR"));
    expect(alertText()).toContain("The server had a problem");
    expect(buttonNames()).toEqual(["Try again"]);
    first.unmount();
    show(normaliseError(502, "<html>Bad gateway</html>", null));
    expect(alertText()).toContain("The server had a problem");
    expect(buttonNames()).toEqual(["Try again"]);
  });
});

describe("ErrorScreen: unknown codes, details and art (3.5 to 3.8, 3.27, 3.28)", () => {
  const unknown = { error_code: "SOMETHING_NEW", message: "Brand new failure", message_ur: "بالکل نئی خرابی" };

  it("shows the generic text with try again, and message_ur only in Urdu", () => {
    const en = show(new ApiError(unknown), "en");
    expect(alertText()).toContain("Something went wrong");
    expect(alertText()).not.toContain(unknown.message_ur);
    expect(buttonNames()).toEqual(["Try again"]);
    en.unmount();
    show(new ApiError(unknown), "ur");
    expect(alertText()).toContain("کچھ غلط ہو گیا");
    expect(alertText()).toContain(unknown.message_ur);
  });

  it("shows no detail line for an unknown code without message_ur in Urdu", () => {
    show(new ApiError({ error_code: "SOMETHING_NEW", message: "Brand new failure" }), "ur");
    expect(screen.getByRole("alert").querySelectorAll("p")).toHaveLength(1);
  });

  it("does not use message_ur for a known code in Urdu", () => {
    show(recorded("NO_BALANCE_DUE"), "ur");
    expect(alertText()).not.toContain(fixtures.errors.NO_BALANCE_DUE?.body.message_ur);
  });

  it("keeps the English message in a closed details element, outside the alert", () => {
    const { container } = show(new ApiError(unknown));
    const details = container.querySelector("details");
    expect(details).not.toBeNull();
    expect(details?.open).toBe(false);
    expect(within(details as HTMLElement).getByText(unknown.message)).toBeInTheDocument();
    expect(alertText()).not.toContain(unknown.message);
  });

  it("shows decorative art with empty alt that ignores pointer events", () => {
    const { container } = show(recorded("READER_BUSY"));
    const img = container.querySelector("img");
    expect(img?.getAttribute("alt")).toBe("");
    expect(img?.getAttribute("aria-hidden")).toBe("true");
    expect(img?.className).toContain("pointer-events-none");
    expect(img?.getAttribute("data-art")).toBe("lantern");
  });

  it("never shows a {placeholder} for any catalog code in any Language", () => {
    for (const lang of ["en", "roman", "ur"] as const) {
      for (const code of REQUIRED_ERROR_CODES) {
        const view = show(new ApiError({ error_code: code, message: "x" }), lang);
        expect(view.container.textContent).not.toMatch(/[{}]/);
        view.unmount();
      }
    }
  });
});

describe("NoticeBanner (3.26, 3.27)", () => {
  function showNotice(code: string, lang: Language = "en") {
    localStorage.setItem(STORAGE_KEYS.lang, lang);
    const onDismiss = vi.fn();
    const notice = fixtures.notices[code] ?? { code, message: "note", message_ur: "" };
    render(
      <LanguageProvider>
        <NoticeBanner notice={notice} onDismiss={onDismiss} />
      </LanguageProvider>,
    );
    return onDismiss;
  }

  it("announces CORRECTION_LOG_FAILED as a status and stays until dismissed", () => {
    vi.useFakeTimers();
    const onDismiss = showNotice("CORRECTION_LOG_FAILED");
    const status = screen.getByRole("status");
    expect(status).toHaveTextContent("Your change is saved");
    expect(status).toHaveTextContent("correction");
    act(() => vi.advanceTimersByTime(10 * 60_000));
    expect(screen.getByRole("status")).toBeInTheDocument();
    expect(onDismiss).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: "OK, hide this message" }));
    expect(onDismiss).toHaveBeenCalledTimes(1);
  });

  it("uses the Frontend Urdu text for a known notice", () => {
    showNotice("CORRECTION_LOG_FAILED", "ur");
    expect(screen.getByRole("status")).toHaveTextContent("آپ کی تبدیلی محفوظ ہے");
  });
});

describe("ReadAloudButton (6.2, 6.7, 6.10)", () => {
  type W = { speechSynthesis?: unknown; SpeechSynthesisUtterance?: unknown };
  const win = window as unknown as W;
  afterEach(() => {
    delete win.speechSynthesis;
    delete win.SpeechSynthesisUtterance;
  });

  class FakeUtterance {
    voice: unknown = null;
    lang = "";
    onend: (() => void) | null = null;
    onerror: (() => void) | null = null;
    constructor(public text: string) {}
  }

  function install(voiceLangs: string[]) {
    const speak = vi.fn();
    win.speechSynthesis = {
      getVoices: () => voiceLangs.map((lang) => ({ lang, name: lang })),
      speak,
      cancel: vi.fn(),
    };
    win.SpeechSynthesisUtterance = FakeUtterance;
    return speak;
  }

  function Item({ lang }: { lang: Language }) {
    const speech = useSpeechOutput();
    return <ReadAloudButton id="row-1" item={{ text: "Ali 500 rupees", lang }} speech={speech} />;
  }

  function renderItem(lang: Language = "en") {
    render(
      <LanguageProvider>
        <Item lang={lang} />
      </LanguageProvider>,
    );
  }

  it("is hidden when the browser has no Speech_Output", () => {
    renderItem();
    expect(screen.queryByRole("button")).toBeNull();
  });

  it("speaks the item and turns into Stop while speaking", () => {
    const speak = install(["en-US"]);
    renderItem();
    fireEvent.click(screen.getByRole("button", { name: "Read aloud" }));
    expect(speak).toHaveBeenCalledTimes(1);
    expect((speak.mock.calls[0]?.[0] as FakeUtterance).text).toBe("Ali 500 rupees");
    expect(screen.getByRole("button", { name: "Stop" })).toBeInTheDocument();
  });

  it("shows an unavailable message and speaks nothing without a voice for the item's Language", () => {
    const speak = install(["en-US"]);
    renderItem("ur");
    fireEvent.click(screen.getByRole("button", { name: "Read aloud" }));
    expect(speak).not.toHaveBeenCalled();
    expect(screen.getByRole("status")).toHaveTextContent("Reading aloud is not available for this item.");
  });
});
