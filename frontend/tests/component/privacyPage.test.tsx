/**
 * Privacy page and not-found screen (Requirements 16.12, 16.13, 16.14, 17.2).
 */
import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it } from "vitest";
import { LANGUAGES, messages, type Language } from "../../src/i18n";
import { STORAGE_KEYS } from "../../src/state/storage";
import { openAt } from "../helpers/renderApp";

const ITEM_KEYS = [
  "privacy.item.server",
  "privacy.item.vision",
  "privacy.item.whatsapp",
  "privacy.item.speech",
] as const;

function openIn(lang: Language, path: string) {
  localStorage.setItem(STORAGE_KEYS.lang, lang);
  return openAt(path);
}

afterEach(() => {
  window.history.pushState({}, "", "/");
});

describe("PrivacyPage", () => {
  it.each(LANGUAGES)("lists exactly the four items leaving the phone in %s", (lang) => {
    openIn(lang, "/privacy");
    const list = screen.getByRole("list", { name: messages[lang]["privacy.listLabel"] });
    const items = within(list).getAllByRole("listitem");
    expect(items).toHaveLength(4);
    items.forEach((item, i) => expect(item).toHaveTextContent(messages[lang][ITEM_KEYS[i]!]));
    expect(screen.getAllByRole("heading", { level: 1 })).toHaveLength(1);
    expect(screen.getByText(messages[lang]["privacy.demo"])).toBeInTheDocument();
  });

  it.each([
    ["ur", "rtl"],
    ["en", "ltr"],
    ["roman", "ltr"],
  ] as const)("renders %s with dir=%s", (lang, dir) => {
    const { container } = openIn(lang, "/privacy");
    expect(container.querySelector("[data-privacy-page]")).toHaveAttribute("dir", dir);
  });
});

describe("NotFoundPage", () => {
  it.each(LANGUAGES)("shows the not-found screen in %s with a button that goes to /", async (lang) => {
    const user = userEvent.setup();
    openIn(lang, "/nowhere/at/all");
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent(messages[lang]["shell.notFound.title"]);
    await user.click(screen.getByRole("link", { name: messages[lang]["shell.notFound.goHome"] }));
    expect(window.location.pathname).toBe("/");
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent(messages[lang]["shell.title.capture"]);
  });
});
