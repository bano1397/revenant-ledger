import { describe, expect, it } from "vitest";
import { en as baseEn } from "../../src/i18n/en";
import { LANGUAGES, MESSAGE_KEYS, NAMESPACES, messages } from "../../src/i18n";
import { placeholdersOf } from "../../src/i18n/keys";
import { renderTemplate } from "../../src/i18n/template";

describe("i18n keys", () => {
  it("has a non-empty text for every key in all three Languages", () => {
    expect(MESSAGE_KEYS.length).toBeGreaterThan(0);
    for (const lang of LANGUAGES) {
      expect(Object.keys(messages[lang]).sort()).toEqual([...MESSAGE_KEYS].sort());
      for (const key of MESSAGE_KEYS) {
        expect(messages[lang][key].trim(), `${lang}:${key}`).not.toBe("");
      }
    }
  });

  it("uses the same placeholder set for a key in every Language", () => {
    for (const key of MESSAGE_KEYS) {
      const expected = placeholdersOf(messages.en[key]);
      expect(placeholdersOf(messages.ur[key]), `ur:${key}`).toEqual(expected);
      expect(placeholdersOf(messages.roman[key]), `roman:${key}`).toEqual(expected);
    }
  });

  it("has no key defined twice across the base and namespace modules", () => {
    const seen = new Set<string>(Object.keys(baseEn));
    for (const [name, ns] of Object.entries(NAMESPACES)) {
      for (const key of Object.keys(ns.en)) {
        expect(seen.has(key), `${name}:${key}`).toBe(false);
        seen.add(key);
      }
    }
  });

  it("labels the Language_Switch choices in their own script and the entry types per Req 4.17", () => {
    for (const lang of LANGUAGES) {
      expect(messages[lang]["lang.ur"]).toBe("اردو");
      expect(messages[lang]["lang.roman"]).toBe("Roman Urdu");
      expect(messages[lang]["lang.en"]).toBe("English");
    }
    expect([messages.roman["entryType.udhaar"], messages.roman["entryType.jama"]]).toEqual(["udhaar", "jama"]);
    expect([messages.ur["entryType.udhaar"], messages.ur["entryType.jama"]]).toEqual(["ادھار", "جمع"]);
    expect([messages.en["entryType.udhaar"], messages.en["entryType.jama"]]).toEqual([
      "Credit given (udhaar)",
      "Payment received (jama)",
    ]);
  });
});

describe("renderTemplate", () => {
  it("fills values and keeps an optional clause whose values are present", () => {
    expect(renderTemplate("Already uploaded[[ (page {page_id})]].", { page_id: "p1" })).toBe(
      "Already uploaded (page p1).",
    );
  });

  it("drops an optional clause with a missing value", () => {
    expect(renderTemplate("Already uploaded[[ (page {page_id})]].", {})).toBe("Already uploaded.");
  });

  it("drops a missing placeholder with its nearest whitespace and leaves no brace", () => {
    expect(renderTemplate("Wait {n} seconds", {})).toBe("Wait seconds");
    expect(renderTemplate("Hello {name}", {})).toBe("Hello");
  });

  it("inserts values unchanged, even when they contain braces", () => {
    expect(renderTemplate("Name: {name}", { name: " {Ali} " })).toBe("Name:  {Ali} ");
  });
});
