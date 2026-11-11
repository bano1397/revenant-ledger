import { afterEach, describe, expect, it, vi } from "vitest";
import { z } from "zod";
import { createApiClient, isAbortError, TIMEOUT_MS, UPLOAD_TIMEOUT_MS } from "../../src/api/client";
import { ApiError, normaliseError, retryAfterFrom } from "../../src/api/errors";
import { fetchTransport } from "../../src/api/fetchTransport";
import { buildQuery, loadAll, windowItems } from "../../src/api/paging";
import { currentTransport, setTransportProvider } from "../../src/api/registry";
import type { Transport } from "../../src/api/transport";
import { resolveApiUrl, resolveImageUrl, setImageResolver } from "../../src/api/urls";

const BASE = "http://api.test";
const Ok = z.object({ ok: z.boolean() });

type Call = { url: string; init: RequestInit };

/** A transport that records calls and answers with `respond` (default 200 {ok:true}). */
function recorder(respond: (call: Call) => Promise<Response> = async () => Response.json({ ok: true })) {
  const calls: Call[] = [];
  const transport: Transport = (url, init) => {
    const call = { url, init };
    calls.push(call);
    return respond(call);
  };
  return { calls, client: createApiClient({ getTransport: () => transport, baseUrl: BASE }) };
}

/** Never answers unless the signal aborts, like a real fetch that hangs. */
const hanging = ({ init }: Call) =>
  new Promise<Response>((_, reject) => {
    init.signal?.addEventListener("abort", () => reject(new DOMException("aborted", "AbortError")));
  });

async function caught(promise: Promise<unknown>): Promise<unknown> {
  try {
    await promise;
  } catch (error) {
    return error;
  }
  throw new Error("expected a rejection");
}

afterEach(() => {
  vi.useRealTimers();
  setTransportProvider(null);
  setImageResolver(null);
});

describe("ApiClient timeouts and aborts", () => {
  it("a request with no response within 30 s becomes NETWORK_ERROR with no http_status", async () => {
    vi.useFakeTimers();
    const { client } = recorder(hanging);
    const result = caught(client.get("/x", Ok));
    await vi.advanceTimersByTimeAsync(TIMEOUT_MS);
    const error = (await result) as ApiError;
    expect(error).toBeInstanceOf(ApiError);
    expect(error.error_code).toBe("NETWORK_ERROR");
    expect("http_status" in error).toBe(false);
  });

  it("uploads wait 60 s before timing out", async () => {
    vi.useFakeTimers();
    const { client } = recorder(hanging);
    let settled = false;
    const result = caught(client.upload("/pages", new FormData(), Ok)).finally(() => (settled = true));
    await vi.advanceTimersByTimeAsync(TIMEOUT_MS + 1);
    expect(settled).toBe(false);
    await vi.advanceTimersByTimeAsync(UPLOAD_TIMEOUT_MS - TIMEOUT_MS);
    expect(((await result) as ApiError).error_code).toBe("NETWORK_ERROR");
  });

  it("a caller abort rejects with AbortError, not an ApiError", async () => {
    const { client } = recorder(hanging);
    const controller = new AbortController();
    const result = caught(client.get("/x", Ok, { signal: controller.signal }));
    controller.abort();
    const error = await result;
    expect(isAbortError(error)).toBe(true);
    expect(error).not.toBeInstanceOf(ApiError);
  });

  it("an already aborted signal sends nothing", async () => {
    const { client, calls } = recorder();
    const controller = new AbortController();
    controller.abort();
    expect(isAbortError(await caught(client.get("/x", Ok, { signal: controller.signal })))).toBe(true);
    expect(calls).toHaveLength(0);
  });

  it("a transport rejection becomes NETWORK_ERROR and is not retried", async () => {
    const { client, calls } = recorder(async () => {
      throw new TypeError("Failed to fetch");
    });
    const error = (await caught(client.get("/x", Ok))) as ApiError;
    expect(error.error_code).toBe("NETWORK_ERROR");
    expect(calls).toHaveLength(1);
  });
});

describe("ApiClient responses", () => {
  it("a 2xx body that fails its schema becomes HTTP_ERROR with the status", async () => {
    const { client } = recorder(async () => Response.json({ ok: "yes" }, { status: 200 }));
    const error = (await caught(client.get("/x", Ok))) as ApiError;
    expect(error.error_code).toBe("HTTP_ERROR");
    expect(error.http_status).toBe(200);
  });

  it("a 2xx body that is not JSON becomes NETWORK_ERROR", async () => {
    const { client } = recorder(async () => new Response("<html>", { status: 200 }));
    expect(((await caught(client.get("/x", Ok))) as ApiError).error_code).toBe("NETWORK_ERROR");
  });

  it("a Backend error body becomes an ApiError with its pass-through fields", async () => {
    const body = { error_code: "READER_BUSY", message: "busy", message_ur: "مصروف", page_id: "p1", retry_after_seconds: 7 };
    const { client } = recorder(async () => Response.json(body, { status: 503 }));
    const error = (await caught(client.get("/x", Ok))) as ApiError;
    expect(error).toMatchObject({ ...body, http_status: 503 });
  });

  it("blob returns the bytes with their content type", async () => {
    const { client } = recorder(async () => new Response(new Uint8Array([1, 2, 3]), { headers: { "Content-Type": "image/png" } }));
    const blob = await client.blob("/reminders/r1/proof");
    expect(blob.type).toBe("image/png");
    expect(blob.size).toBe(3);
  });
});

describe("ApiClient requests", () => {
  it("sends JSON with only Content-Type, GET with no header, uploads as multipart with no header", async () => {
    const { client, calls } = recorder();
    await client.send("POST", "/queries", { text: "hi", amount_paisa: 150050 }, Ok);
    await client.get("/x", Ok);
    const form = new FormData();
    form.append("file", new File([new Uint8Array([1])], "p.png", { type: "image/png" }));
    await client.upload("/pages", form, Ok);

    const [json, get, upload] = calls;
    expect(new Headers(json.init.headers).get("Content-Type")).toBe("application/json");
    expect([...new Headers(json.init.headers).keys()]).toEqual(["content-type"]);
    expect(JSON.parse(json.init.body as string)).toEqual({ text: "hi", amount_paisa: 150050 });
    expect(json.init.body).toContain('"amount_paisa":150050');
    expect(get.init.headers).toBeUndefined();
    expect(get.init.body).toBeUndefined();
    expect(upload.init.body).toBeInstanceOf(FormData);
    expect(upload.init.headers).toBeUndefined();
    expect(calls.every((c) => c.init.credentials === undefined)).toBe(true);
  });

  it("rejects a non-integer _paisa value before any request", async () => {
    const { client, calls } = recorder();
    const error = (await caught(client.send("PATCH", "/x", { amount_paisa: 10.5 }, Ok))) as ApiError;
    expect(error.error_code).toBe("VALIDATION_ERROR");
    expect("http_status" in error).toBe(false);
    expect(calls).toHaveLength(0);
  });

  it("sends requests only to the base URL", async () => {
    const { client, calls } = recorder();
    await client.get("/pages", Ok, { query: { limit: 200, offset: 0, status: "ready_for_review" } });
    await client.send("POST", "/pages/a%2Fb/read", undefined, Ok);
    for (const bad of ["https://evil.test/x", "//evil.test/x", "x", "/\\evil.test"]) {
      expect(((await caught(client.get(bad, Ok))) as ApiError).error_code).toBe("VALIDATION_ERROR");
    }
    expect(calls.map((c) => c.url)).toEqual([
      `${BASE}/pages?limit=200&offset=0&status=ready_for_review`,
      `${BASE}/pages/a%2Fb/read`,
    ]);
    expect(calls.every((c) => new URL(c.url).origin === BASE)).toBe(true);
  });

  it("asks the registry for the transport on every call", async () => {
    expect(currentTransport()).toBe(fetchTransport);
    const first = recorder();
    const second = recorder();
    let active: Transport = (url, init) => {
      first.calls.push({ url, init });
      return Promise.resolve(Response.json({ ok: true }));
    };
    setTransportProvider(() => active);
    const client = createApiClient({ getTransport: currentTransport, baseUrl: BASE });
    await client.get("/a", Ok);
    active = (url, init) => {
      second.calls.push({ url, init });
      return Promise.resolve(Response.json({ ok: true }));
    };
    await client.get("/b", Ok);
    expect(first.calls.map((c) => c.url)).toEqual([`${BASE}/a`]);
    expect(second.calls.map((c) => c.url)).toEqual([`${BASE}/b`]);
    setTransportProvider(null);
    expect(currentTransport()).toBe(fetchTransport);
  });
});

describe("errors, paging and URL helpers (examples)", () => {
  it("normaliseError: non-Backend body is HTTP_ERROR; Retry-After header is a fallback", () => {
    expect(normaliseError(502, "Bad gateway", "5")).toMatchObject({ error_code: "HTTP_ERROR", http_status: 502, retry_after_seconds: 5 });
    expect(normaliseError(500, '{"message":"x"}', null).error_code).toBe("HTTP_ERROR");
    expect(retryAfterFrom({ retry_after_seconds: 3 }, "9")).toBe(3);
    expect(retryAfterFrom({ retry_after_seconds: -1 }, "9")).toBe(9);
    expect(retryAfterFrom({}, "1.5")).toBeUndefined();
    expect(retryAfterFrom({}, null)).toBeUndefined();
  });

  it("buildQuery skips undefined, encodes strings and rejects bad numbers", () => {
    expect(buildQuery({})).toBe("");
    expect(buildQuery({ name: "Ali Raza", x: undefined, limit: 50 })).toBe("?name=Ali%20Raza&limit=50");
    expect(() => buildQuery({ offset: -1 })).toThrow(ApiError);
    expect(() => buildQuery({ limit: 1.5 })).toThrow(ApiError);
  });

  it("loadAll reads every page in order", async () => {
    const source = Array.from({ length: 5 }, (_, i) => i);
    const offsets: number[] = [];
    const result = await loadAll(async (limit, offset) => {
      offsets.push(offset);
      return { items: source.slice(offset, offset + limit), total: source.length, limit, offset };
    }, 2);
    expect(result).toEqual({ items: source, total: 5 });
    expect(offsets).toEqual([0, 2, 4]);
  });

  it("windowItems shows a prefix and says whether more remain", () => {
    expect(windowItems([1, 2, 3], 2)).toEqual({ visible: [1, 2], hasMore: true, next: 3 });
    expect(windowItems([1, 2, 3], 3).hasMore).toBe(false);
  });

  it("resolves Backend paths against the base URL and lets Demo Mode swap image URLs", () => {
    expect(resolveApiUrl("/pages/p1/rows/r1/crop", BASE)).toBe(`${BASE}/pages/p1/rows/r1/crop`);
    expect(() => resolveApiUrl("https://evil.test/x", BASE)).toThrow(TypeError);
    setImageResolver((path) => `/assets${path}`);
    expect(resolveImageUrl("/pages/p1/image")).toBe("/assets/pages/p1/image");
  });
});
