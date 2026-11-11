import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { Button } from "../../src/components/Button";
import { Field, INPUT_CLASS } from "../../src/components/Field";
import { ICONS, Icon } from "../../src/components/Icon";
import { IsolatedText } from "../../src/components/IsolatedText";
import { RupeeText } from "../../src/components/RupeeText";
import { Skeleton } from "../../src/components/Skeleton";
import { LanguageProvider } from "../../src/state/LanguageProvider";
import { STORAGE_KEYS } from "../../src/state/storage";

function classesOf(el: Element): string[] {
  return (el.getAttribute("class") ?? "").split(/\s+/);
}

describe("Button", () => {
  it("is at least 48 px for every variant and 64 px for a primary action", () => {
    render(
      <div>
        <Button icon="confirm" label="Confirm" variant="primary" />
        <Button icon="edit" label="Edit" />
        <Button icon="reject" label="Reject" variant="danger" />
      </div>,
    );
    const primary = screen.getByRole("button", { name: "Confirm" });
    expect(classesOf(primary)).toEqual(expect.arrayContaining(["min-h-16", "min-w-12"]));
    for (const name of ["Edit", "Reject"]) {
      const btn = screen.getByRole("button", { name });
      expect(classesOf(btn)).toEqual(expect.arrayContaining(["min-h-12", "min-w-12"]));
      expect(classesOf(btn)).not.toContain("min-h-16");
    }
  });

  it("shows an icon with its label and has a focus ring of at least 2 px", () => {
    render(<Button icon="camera" label="Take photo" variant="primary" />);
    const btn = screen.getByRole("button", { name: "Take photo" });
    expect(btn).toHaveAttribute("type", "button");
    expect(btn.querySelector("svg[data-icon='camera']")).not.toBeNull();
    expect(screen.getByText("Take photo")).toBeVisible();
    expect(classesOf(btn)).toEqual(
      expect.arrayContaining(["focus-visible:outline", "focus-visible:outline-[3px]", "focus-visible:outline-offset-2"]),
    );
  });

  it("keeps the label as the accessible name of an icon-only button", () => {
    render(<Button icon="readAloud" label="Read aloud" iconOnly />);
    expect(screen.getByRole("button", { name: "Read aloud" })).toBeInTheDocument();
  });
});

describe("Icon", () => {
  it("uses a different icon for every action name", () => {
    const glyphs = Object.values(ICONS);
    expect(new Set(glyphs).size).toBe(glyphs.length);
  });

  it("mirrors directional icons in RTL only", () => {
    const { container } = render(
      <div>
        <Icon name="back" />
        <Icon name="confirm" />
      </div>,
    );
    expect(classesOf(container.querySelector("[data-icon='back']") as Element)).toContain("rtl:-scale-x-100");
    expect(classesOf(container.querySelector("[data-icon='confirm']") as Element)).not.toContain("rtl:-scale-x-100");
  });

  it("is named when it carries a label", () => {
    render(<Icon name="lantern" label="Lantern" />);
    expect(screen.getByRole("img", { name: "Lantern" })).toBeInTheDocument();
  });
});

describe("Field", () => {
  it("requires a visible label tied to its control", () => {
    render(<Field label="Amount">{(control) => <input {...control} className={INPUT_CLASS} defaultValue="12" />}</Field>);
    const input = screen.getByLabelText("Amount");
    expect(input).toHaveValue("12");
    expect(screen.getByText("Amount")).toBeVisible();
    expect(input).toHaveAttribute("aria-invalid", "false");
    expect(classesOf(input)).toContain("min-h-12");
  });

  it("rejects a Field without a label at compile time", () => {
    // @ts-expect-error label is required
    const el = <Field>{(control) => <input {...control} />}</Field>;
    expect(el).toBeTruthy();
  });

  it("shows the error as text with an icon next to the input and keeps the typed value", () => {
    render(
      <Field label="Amount" error="This amount is not valid" errorLabel="Error">
        {(control) => <input {...control} defaultValue="1.234" />}
      </Field>,
    );
    const input = screen.getByLabelText("Amount");
    expect(input).toHaveValue("1.234");
    expect(input).toHaveAttribute("aria-invalid", "true");
    expect(input).toHaveAccessibleDescription("Error: This amount is not valid");
    const errorText = screen.getByText("This amount is not valid");
    const errorLine = errorText.closest("p") as HTMLElement;
    expect(errorLine.querySelector("svg[data-icon='alert']")).not.toBeNull();
  });
});

describe("IsolatedText", () => {
  it("renders Backend text unchanged inside a dir=auto isolate", () => {
    const text = "  Ali علی 0300-1234567\nدودھ  ";
    const { container } = render(<IsolatedText text={text} />);
    const span = container.querySelector("span") as HTMLElement;
    expect(span.textContent).toBe(text);
    expect(span).toHaveAttribute("dir", "auto");
    expect(span.style.unicodeBidi).toBe("isolate");
  });
});

describe("RupeeText", () => {
  it("shows Rupee_Display in the active Language", () => {
    localStorage.setItem(STORAGE_KEYS.lang, "ur");
    localStorage.setItem(STORAGE_KEYS.urduDigits, "1");
    render(
      <LanguageProvider>
        <RupeeText paisa={150050} />
      </LanguageProvider>,
    );
    expect(screen.getByText("۱,۵۰۰.۵۰ روپے")).toBeInTheDocument();
  });

  it("shows a negative balance as an advance with an icon and no minus sign", () => {
    localStorage.setItem(STORAGE_KEYS.lang, "en");
    const { container } = render(
      <LanguageProvider>
        <RupeeText paisa={-25000} balance />
      </LanguageProvider>,
    );
    expect(screen.getByText("Rs. 250")).toBeInTheDocument();
    expect(screen.getByText("Advance")).toBeInTheDocument();
    expect(container.querySelector("svg[data-icon='advance']")).not.toBeNull();
    expect(container.textContent).not.toContain("-");
  });
});

describe("decoration", () => {
  it("hides decorative elements from assistive technology and from pointer events", () => {
    const { container } = render(
      <div>
        <Skeleton label="Loading" lines={2} />
        <Icon name="ghost" />
      </div>,
    );
    expect(screen.getByRole("status")).toHaveTextContent("Loading");
    const decor = [
      ...container.querySelectorAll("[data-decor='skeleton']"),
      container.querySelector("[data-icon='ghost']") as Element,
    ];
    expect(decor).toHaveLength(3);
    for (const el of decor) {
      expect(el).toHaveAttribute("aria-hidden", "true");
      expect(classesOf(el)).toContain("pointer-events-none");
    }
  });
});
