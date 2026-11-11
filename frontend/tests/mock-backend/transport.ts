/**
 * The Mock_Backend as a Transport for Vitest. Requests go to `handle` and
 * never leave the process. A request to another origin, or to a route the
 * Backend does not have, rejects with `Unhandled request: METHOD URL`
 * (Requirement 18.3) and is recorded in `unhandled`.
 */
import type { Transport } from "../../src/api/transport";
import { DEFAULT_API_URL } from "../../src/config/env";
import { createMockState, handle, type FormBody, type MockRequest, type MockResponse, type MockState } from "./handler";

export interface MockTransport {
  transport: Transport;
  state: MockState;
  /** Every request the mock could not answer, as `METHOD URL`. */
  unhandled: string[];
}

function isFormData(body: unknown): body is FormData {
  return typeof body === "object" && body !== null && typeof (body as FormData).getAll === "function";
}

function headerValue(headers: HeadersInit | undefined, name: string): string | undefined {
  if (headers === undefined) return undefined;
  return new Headers(headers).get(name) ?? undefined;
}

function readBody(init: RequestInit): Pick<MockRequest, "body" | "bodyKind" | "contentType"> {
  const contentType = headerValue(init.headers, "Content-Type");
  const body = init.body;
  if (body === undefined || body === null) return { body: undefined, bodyKind: "none", contentType };
  if (isFormData(body)) {
    const form: FormBody = {};
    for (const [key, value] of body.entries()) {
      const item =
        typeof value === "string" ? value : { filename: value.name, contentType: value.type, size: value.size };
      (form[key] ??= []).push(item);
    }
    return { body: form, bodyKind: "form", contentType: contentType ?? "multipart/form-data" };
  }
  if (typeof body === "string") {
    try {
      return { body: JSON.parse(body) as unknown, bodyKind: "json", contentType };
    } catch {
      return { body, bodyKind: "json", contentType };
    }
  }
  throw new Error("Mock_Backend transport supports only JSON strings and FormData bodies");
}

function toResponse(res: MockResponse): Response {
  const headers = new Headers(res.headers);
  if (res.status === 204) return new Response(null, { status: 204, headers });
  if (res.bytes !== undefined) {
    headers.set("Content-Type", res.contentType ?? "application/octet-stream");
    // Raw bytes, not a Blob: under jsdom the global Blob is not the one Response reads.
    return new Response(res.bytes, { status: res.status, headers });
  }
  headers.set("Content-Type", res.contentType ?? "application/json");
  return new Response(JSON.stringify(res.json ?? null), { status: res.status, headers });
}

/**
 * A Transport over a Mock_Backend state. `baseUrl` is the API_Base_URL the
 * client under test uses (default `http://localhost:8000`); any other origin
 * is unhandled.
 */
export function createMockTransport(
  opts: { state?: MockState; baseUrl?: string } = {},
): MockTransport {
  const state = opts.state ?? createMockState();
  const base = new URL(opts.baseUrl ?? DEFAULT_API_URL);
  const basePath = base.pathname.replace(/\/$/, "");
  const unhandled: string[] = [];

  const transport: Transport = async (url, init) => {
    const method = (init.method ?? "GET").toUpperCase();
    const fail = () => {
      unhandled.push(`${method} ${url}`);
      return new Error(`Unhandled request: ${method} ${url}`);
    };
    let parsed: URL;
    try {
      parsed = new URL(url);
    } catch {
      throw fail();
    }
    if (parsed.origin !== base.origin || !parsed.pathname.startsWith(basePath)) throw fail();
    if (init.signal?.aborted) throw new DOMException("The operation was aborted.", "AbortError");
    const req: MockRequest = {
      method,
      path: parsed.pathname.slice(basePath.length) || "/",
      query: Object.fromEntries(parsed.searchParams),
      ...readBody(init),
    };
    const res = handle(req, state);
    if (res === undefined) throw fail();
    return toResponse(res);
  };

  return { transport, state, unhandled };
}
