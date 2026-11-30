import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { App } from "../src/App";

describe("smoke", () => {
  it("renders the app", () => {
    render(<App />);
    expect(screen.getByText("Revenant Ledger")).toBeInTheDocument();
  });

  it("blocks unmocked fetch calls", () => {
    expect(() => fetch("http://x.test/a")).toThrow("Unhandled request: http://x.test/a");
  });

  it("starts each test with empty localStorage", () => {
    expect(localStorage.length).toBe(0);
    localStorage.setItem("k", "v");
  });

  it("resets localStorage between tests", () => {
    expect(localStorage.getItem("k")).toBeNull();
  });
});
