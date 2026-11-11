import { act, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { LANGUAGES } from "../../src/i18n";
import { LanguageProvider, resolveInitialLanguage, useLanguage } from "../../src/state/LanguageProvider";
import { STORAGE_KEYS } from "../../src/state/storage";

function Probe() {
  const { t, setLanguage, lang } = useLanguage();
  return (
    <div>
      <p data-testid="text">{t("nav.customers")}</p>
      <p data-testid="lang">{lang}</p>
      {LANGUAGES.map((l) => (
        <button key={l} type="button" onClick={() => setLanguage(l)}>
          {`pick-${l}`}
        </button>
      ))}
    </div>
  );
}

function renderProbe() {
  return render(
    <LanguageProvider>
      <Probe />
    </LanguageProvider>,
  );
}

beforeEach(() => {
  document.documentElement.removeAttribute("lang");
  document.documentElement.removeAttribute("dir");
});

afterEach(() => {
  vi.restoreAllMocks();
});

describe("LanguageProvider", () => {
  it("changes text, lang and dir within one render when the Language changes", async () => {
    const user = userEvent.setup();
    renderProbe();
    expect(screen.getByTestId("text")).toHaveTextContent("Customers");
    expect(document.documentElement.lang).toBe("en");
    expect(document.documentElement.dir).toBe("ltr");

    await user.click(screen.getByText("pick-ur"));
    expect(screen.getByTestId("text")).toHaveTextContent("گاہک");
    expect(document.documentElement.lang).toBe("ur");
    expect(document.documentElement.dir).toBe("rtl");

    await user.click(screen.getByText("pick-roman"));
    expect(screen.getByTestId("text")).toHaveTextContent("Gahak");
    expect(document.documentElement.lang).toBe("ur-Latn");
    expect(document.documentElement.dir).toBe("ltr");

    expect(localStorage.getItem(STORAGE_KEYS.lang)).toBe("roman");
  });

  it("restores a valid Language from localStorage", () => {
    localStorage.setItem(STORAGE_KEYS.lang, "ur");
    renderProbe();
    expect(screen.getByTestId("lang")).toHaveTextContent("ur");
    expect(document.documentElement.dir).toBe("rtl");
  });

  it("falls back to the browser language for an invalid stored value", () => {
    localStorage.setItem(STORAGE_KEYS.lang, "urdu");
    vi.spyOn(navigator, "language", "get").mockReturnValue("ur-PK");
    renderProbe();
    expect(screen.getByTestId("lang")).toHaveTextContent("ur");
  });

  it("keeps working when storage is blocked", async () => {
    vi.spyOn(Storage.prototype, "getItem").mockImplementation(() => {
      throw new DOMException("blocked", "SecurityError");
    });
    vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => {
      throw new DOMException("blocked", "SecurityError");
    });
    const user = userEvent.setup();
    renderProbe();
    expect(screen.getByTestId("lang")).toHaveTextContent("en");
    await act(async () => {
      await user.click(screen.getByText("pick-ur"));
    });
    expect(screen.getByTestId("lang")).toHaveTextContent("ur");
  });
});

describe("resolveInitialLanguage", () => {
  it("prefers a valid stored value, then an ur browser language, then English", () => {
    expect(resolveInitialLanguage("roman", "ur")).toBe("roman");
    expect(resolveInitialLanguage(null, "ur-PK")).toBe("ur");
    expect(resolveInitialLanguage("xx", "en-GB")).toBe("en");
    expect(resolveInitialLanguage(undefined, undefined)).toBe("en");
  });
});
