import { z, type ZodType } from "zod";
import { clientValidationError, networkError, normaliseError, responseShapeError } from "./errors";
import { buildQuery, type Query } from "./paging";
import { paginated, type Paginated } from "./schemas";
import type { Transport } from "./transport";
import { isApiPath } from "./urls";

/** Default request limit (Requirement 2.5). */
export const TIMEOUT_MS = 30_000;
/** Limit for `POST /pages` and `POST /imports` (Requirements 8.15, 15.5). */
export const UPLOAD_TIMEOUT_MS = 60_000;

export interface RequestOptions {
  query?: Query;
  timeoutMs?: number;
  /** A caller abort (cancel button) rejects with a DOMException named `AbortError`. */
  signal?: AbortSignal;
}

export type SendMethod = "POST" | "PATCH" | "PUT";

export interface ApiClient {
  get<T>(path: string, schema: ZodType<T>, opts?: RequestOptions): Promise<T>;
  /** A `Paginated` list endpoint; `limit` and `offset` go in `opts.query`. */
  getPage<T>(path: string, item: ZodType<T>, opts?: RequestOptions): Promise<Paginated<T>>;
  /** A bare-array list endpoint (F1); sends no `limit` or `offset`. */
  getArray<T>(path: string, item: ZodType<T>, opts?: RequestOptions): Promise<T[]>;
  send<T>(method: SendMethod, path: string, body: unknown, schema: ZodType<T>, opts?: RequestOptions): Promise<T>;
  /** `multipart/form-data` POST with the 60 s limit. */
  upload<T>(path: string, form: FormData, schema: ZodType<T>, opts?: RequestOptions): Promise<T>;
  blob(path: string, opts?: RequestOptions): Promise<Blob>;
}

export interface ApiClientConfig {
  /** Called per request, so Demo Mode can swap the transport without a new client. */
  getTransport: () => Transport;
  /** The normalised API_Base_URL. */
  baseUrl: string;
}

/**
 * Throws VALIDATION_ERROR if any key ending in `_paisa`, at any depth, holds
 * a value that is not a safe integer (Requirements 2.7, 2.8).
 */
export function assertPaisa(body: unknown): void {
  if (Array.isArray(body)) {
    body.forEach(assertPaisa);
    return;
  }
  if (typeof body !== "object" || body === null) return;
  for (const [key, value] of Object.entries(body)) {
    if (key.endsWith("_paisa") && !(typeof value === "number" && Number.isSafeInteger(value))) {
      throw clientValidationError(key);
    }
    assertPaisa(value);
  }
}

export function abortError(): DOMException {
  return new DOMException("The operation was aborted.", "AbortError");
}

export function isAbortError(value: unknown): boolean {
  return typeof value === "object" && value !== null && (value as { name?: unknown }).name === "AbortError";
}

type Read<R> = (res: Response) => Promise<R>;
type Body = { kind: "none" } | { kind: "json"; value: unknown } | { kind: "form"; value: FormData };

export function createApiClient({ getTransport, baseUrl }: ApiClientConfig): ApiClient {
  function url(path: string, query?: Query): string {
    if (!isApiPath(path)) throw clientValidationError("path");
    return baseUrl + path + buildQuery(query);
  }

  /**
   * One exchange: transport call plus body read, both inside the timeout. No
   * retry (Requirement 2.12). Only `Content-Type` is ever set, and only for
   * JSON bodies (Requirement 1.8); FormData gets its boundary from the browser.
   */
  async function exchange<R>(method: string, path: string, body: Body, opts: RequestOptions, read: Read<R>) {
    const target = url(path, opts.query);
    const init: RequestInit = { method };
    if (body.kind === "json") {
      assertPaisa(body.value);
      init.headers = { "Content-Type": "application/json" };
      init.body = JSON.stringify(body.value);
    } else if (body.kind === "form") {
      init.body = body.value;
    }
    const caller = opts.signal;
    if (caller?.aborted) throw abortError();

    const controller = new AbortController();
    let timedOut = false;
    const timer = setTimeout(() => {
      timedOut = true;
      controller.abort();
    }, opts.timeoutMs ?? TIMEOUT_MS);
    const onCallerAbort = () => controller.abort();
    caller?.addEventListener("abort", onCallerAbort, { once: true });
    const aborted = new Promise<never>((_, reject) => {
      controller.signal.addEventListener("abort", () => reject(abortError()), { once: true });
    });
    aborted.catch(() => undefined);

    try {
      const run = async () => {
        const res = await getTransport()(target, { ...init, signal: controller.signal });
        const value = res.ok ? await read(res) : await res.text();
        return { res, value };
      };
      return await Promise.race([run(), aborted]);
    } catch (error) {
      if (timedOut) throw networkError(error);
      if (caller?.aborted) throw abortError();
      throw networkError(error);
    } finally {
      clearTimeout(timer);
      caller?.removeEventListener("abort", onCallerAbort);
    }
  }

  async function json<T>(method: string, path: string, body: Body, schema: ZodType<T>, opts: RequestOptions = {}) {
    const { res, value } = await exchange(method, path, body, opts, (r) => r.text());
    if (!res.ok) throw normaliseError(res.status, value, res.headers.get("Retry-After"));
    let data: unknown;
    try {
      data = JSON.parse(value) as unknown;
    } catch (error) {
      throw networkError(error);
    }
    const parsed = schema.safeParse(data);
    if (!parsed.success) throw responseShapeError(res.status, parsed.error);
    return parsed.data;
  }

  const none: Body = { kind: "none" };

  return {
    get: (path, schema, opts) => json("GET", path, none, schema, opts),
    getPage: (path, item, opts) => json("GET", path, none, paginated(item), opts) as Promise<Paginated<z.output<typeof item>>>,
    getArray: (path, item, opts) => json("GET", path, none, z.array(item), opts),
    send: (method, path, body, schema, opts) =>
      json(method, path, body === undefined ? none : { kind: "json", value: body }, schema, opts),
    upload: (path, form, schema, opts = {}) =>
      json("POST", path, { kind: "form", value: form }, schema, { timeoutMs: UPLOAD_TIMEOUT_MS, ...opts }),
    async blob(path, opts = {}) {
      const { res, value } = await exchange("GET", path, none, opts, async (r) => ({
        type: r.headers.get("Content-Type") ?? "",
        bytes: await r.arrayBuffer(),
      }));
      if (!res.ok) throw normaliseError(res.status, value as string, res.headers.get("Retry-After"));
      const { type, bytes } = value as { type: string; bytes: ArrayBuffer };
      return new Blob([bytes], { type });
    },
  };
}
