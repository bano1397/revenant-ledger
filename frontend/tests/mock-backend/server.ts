/**
 * The Mock_Backend as a real HTTP server for Playwright and Lighthouse
 * (Requirements 18.9, 18.11, 18.13, 19.1). It answers through the same
 * `handle` and `MockState` as the Vitest transport.
 *
 * Run it with `tsx tests/mock-backend/server.ts` (port 8787), or start it from
 * a script with `startMockServer({ port })`.
 *
 * CORS allows only the Frontend origin `http://localhost:3000`. The exposed
 * headers are `Content-Disposition` and `Content-Type`; `Retry-After` is not
 * exposed, so the client reads `retry_after_seconds` from the body (F3).
 */
import { createServer, type IncomingMessage, type ServerResponse } from "node:http";
import type { AddressInfo } from "node:net";
import { pathToFileURL } from "node:url";
import { createMockState, handle, type FormBody, type MockRequest, type MockResponse, type MockState } from "./handler";
export const MOCK_SERVER_PORT = 8787;
export const FRONTEND_ORIGIN = "http://localhost:3000";
/** Larger than the Backend's image limit, so the handler (not the server) rejects big uploads. */
const MAX_BODY_BYTES = 64 * 1024 * 1024;
export const CORS_HEADERS: Readonly<Record<string, string>> = {
  "Access-Control-Allow-Origin": FRONTEND_ORIGIN,
  "Access-Control-Allow-Methods": "GET, POST, PUT, PATCH, DELETE, OPTIONS",
  "Access-Control-Allow-Headers": "Content-Type",
  "Access-Control-Expose-Headers": "Content-Disposition, Content-Type",
  Vary: "Origin",
};
export interface MockServer {
  /** The port actually bound (useful with `port: 0`). */
  port: number;
  host: string | undefined;
  state: MockState;
  close(): Promise<void>;
}
// ------------------------------------------------------------------ multipart
/** The value of a `key=value` parameter in a header such as Content-Disposition. */
function headerParam(header: string, key: string): string | undefined {
  const match = new RegExp(`(?:^|;)\\s*${key}\\s*=\\s*(?:"((?:[^"\\\\]|\\\\.)*)"|([^;]*))`, "i").exec(header);
  if (!match) return undefined;
  return match[1] !== undefined ? match[1].replace(/\\(.)/g, "$1") : match[2].trim();
}
/**
 * A small multipart/form-data reader. Text fields become strings; file parts
 * become `{ filename, contentType, size }`. A malformed body yields the parts
 * read so far, and the handler then reports the missing fields as the
 * Backend would.
 */
export function parseMultipart(body: Buffer, contentType: string): FormBody {
  const form: FormBody = {};
  const boundary = headerParam(contentType, "boundary");
  if (!boundary) return form;
  const delimiter = Buffer.from(`--${boundary}`);
  let pos = body.indexOf(delimiter);
  while (pos >= 0) {
    pos += delimiter.length;
    if (body.subarray(pos, pos + 2).toString("latin1") === "--") break;
    const headerEnd = body.indexOf("\r\n\r\n", pos);
    if (headerEnd < 0) break;
    const next = body.indexOf(Buffer.from(`\r\n--${boundary}`), headerEnd + 4);
    if (next < 0) break;
    const headers = new Map<string, string>();
    for (const line of body.subarray(pos, headerEnd).toString("utf8").split("\r\n")) {
      const colon = line.indexOf(":");
      if (colon > 0) headers.set(line.slice(0, colon).trim().toLowerCase(), line.slice(colon + 1).trim());
    }
    const content = body.subarray(headerEnd + 4, next);
    const disposition = headers.get("content-disposition") ?? "";
    const name = headerParam(disposition, "name");
    if (name !== undefined) {
      const filename = headerParam(disposition, "filename");
      (form[name] ??= []).push(
        filename === undefined
          ? content.toString("utf8")
          : { filename, contentType: headers.get("content-type") ?? "application/octet-stream", size: content.length },
      );
    }
    pos = next + 2;
  }
  return form;
}
// ------------------------------------------------------------------ request and response
class BodyTooLarge extends Error {}
async function readRaw(req: IncomingMessage): Promise<Buffer> {
  const chunks: Buffer[] = [];
  let size = 0;
  for await (const chunk of req) {
    const buf = chunk as Buffer;
    size += buf.length;
    if (size > MAX_BODY_BYTES) throw new BodyTooLarge();
    chunks.push(buf);
  }
  return Buffer.concat(chunks);
}
/** Same body conversion as the Vitest transport: JSON, multipart or none. */
export function toMockBody(raw: Buffer, contentType: string | undefined): Pick<MockRequest, "body" | "bodyKind" | "contentType"> {
  if (raw.length === 0) return { body: undefined, bodyKind: "none", contentType };
  if ((contentType ?? "").toLowerCase().startsWith("multipart/form-data"))
    return { body: parseMultipart(raw, contentType ?? ""), bodyKind: "form", contentType };
  const text = raw.toString("utf8");
  try {
    return { body: JSON.parse(text) as unknown, bodyKind: "json", contentType };
  } catch {
    return { body: text, bodyKind: "json", contentType };
  }
}
function send(res: ServerResponse, out: MockResponse): void {
  const headers: Record<string, string> = { ...out.headers, ...CORS_HEADERS };
  if (out.status === 204) {
    res.writeHead(204, headers).end();
    return;
  }
  if (out.bytes !== undefined) {
    headers["Content-Type"] = out.contentType ?? "application/octet-stream";
    res.writeHead(out.status, headers).end(Buffer.from(out.bytes));
    return;
  }
  headers["Content-Type"] = out.contentType ?? "application/json";
  res.writeHead(out.status, headers).end(JSON.stringify(out.json ?? null));
}
async function route(req: IncomingMessage, res: ServerResponse, state: MockState): Promise<void> {
  const method = (req.method ?? "GET").toUpperCase();
  if (method === "OPTIONS") {
    res.writeHead(204, { ...CORS_HEADERS, "Access-Control-Max-Age": "600" }).end();
    return;
  }
  const url = new URL(req.url ?? "/", "http://mock.invalid");
  let raw: Buffer;
  try {
    raw = await readRaw(req);
  } catch (err) {
    if (!(err instanceof BodyTooLarge)) throw err;
    send(res, { status: 413, json: { detail: "Request body too large" } });
    req.resume();
    return;
  }
  const mockReq: MockRequest = {
    method,
    path: url.pathname,
    query: Object.fromEntries(url.searchParams),
    ...toMockBody(raw, req.headers["content-type"]),
  };
  const out = handle(mockReq, state);
  if (out === undefined) {
    process.stderr.write(`Mock_Backend: unhandled request ${method} ${url.pathname}${url.search}\n`);
    send(res, { status: 404, json: { detail: "Not Found" } });
    return;
  }
  send(res, out);
}
// ------------------------------------------------------------------ lifecycle
/** Start the Mock_Backend on `port` (0 picks a free port). Resolves once it listens. */
export function startMockServer(opts: { port?: number; host?: string; state?: MockState } = {}): Promise<MockServer> {
  const state = opts.state ?? createMockState();
  const server = createServer((req, res) => {
    route(req, res, state).catch((err: unknown) => {
      process.stderr.write(`Mock_Backend: ${err instanceof Error ? err.stack : String(err)}\n`);
      if (!res.headersSent) send(res, { status: 500, json: { detail: "Mock_Backend error" } });
      else res.destroy();
    });
  });
  return new Promise((resolve, reject) => {
    server.once("error", reject);
    server.listen(opts.port ?? MOCK_SERVER_PORT, opts.host, () => {
      server.off("error", reject);
      const close = () =>
        new Promise<void>((done, fail) => {
          server.close((err) => (err ? fail(err) : done()));
          server.closeAllConnections();
        });
      resolve({ port: (server.address() as AddressInfo).port, host: opts.host, state, close });
    });
  });
}
const isMain = process.argv[1] !== undefined && import.meta.url === pathToFileURL(process.argv[1]).href;
if (isMain) {
  startMockServer({ port: MOCK_SERVER_PORT }).then(
    (srv) => {
      process.stdout.write(`Mock_Backend listening on http://localhost:${srv.port}\n`);
      const stop = () => void srv.close().finally(() => process.exit(0));
      process.once("SIGINT", stop);
      process.once("SIGTERM", stop);
    },
    (err: unknown) => {
      process.stderr.write(`Mock_Backend failed to start on port ${MOCK_SERVER_PORT}: ${String(err)}\n`);
      process.exit(1);
    },
  );
}
