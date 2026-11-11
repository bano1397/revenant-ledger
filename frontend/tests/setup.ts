import "@testing-library/jest-dom/vitest";
import { cleanup } from "@testing-library/react";
import { afterEach, beforeEach } from "vitest";

function unhandledFetch(input: RequestInfo | URL): Promise<Response> {
  const url =
    typeof input === "string"
      ? input
      : input instanceof URL
        ? input.href
        : input.url;
  throw new Error(`Unhandled request: ${url}`);
}

beforeEach(() => {
  globalThis.fetch = unhandledFetch as typeof fetch;
  localStorage.clear();
});

afterEach(() => {
  cleanup();
  localStorage.clear();
});
