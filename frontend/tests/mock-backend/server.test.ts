/**
 * The Mock_Backend HTTP server on an ephemeral port. Requests go through
 * `node:http` (the shared test setup replaces `fetch` with a guard).
 */
import { request, type IncomingHttpHeaders } from "node:http";
import { connect } from "node:net";
import { afterEach, describe, expect, it } from "vitest";
import { fixtures, ids, pngBytes } from "./fixtures";
import { startMockServer, type MockServer } from "./server";
const HOST = "127.0.0.1";
interface Reply {
  status: number;
  headers: IncomingHttpHeaders;
  body: Buffer;
}
function call(port: number, method: string, path: string, opts: { headers?: Record<string, string>; body?: Buffer } = {}) {
  return new Promise<Reply>((resolve, reject) => {
    const req = request({ host: HOST, port, method, path, headers: opts.headers }, (res) => {
      const chunks: Buffer[] = [];
      res.on("data", (c: Buffer) => chunks.push(c));
      res.on("end", () => resolve({ status: res.statusCode ?? 0, headers: res.headers, body: Buffer.concat(chunks) }));
    });
    req.on("error", reject);
    req.end(opts.body);
  });
}
function multipart(boundary: string, parts: { name: string; value: string | Buffer; filename?: string; type?: string }[]) {
  const chunks: Buffer[] = [];
  for (const p of parts) {
    const file = p.filename !== undefined ? `; filename="${p.filename}"\r\nContent-Type: ${p.type}` : "";
    chunks.push(Buffer.from(`--${boundary}\r\nContent-Disposition: form-data; name="${p.name}"${file}\r\n\r\n`));
    chunks.push(Buffer.isBuffer(p.value) ? p.value : Buffer.from(p.value));
    chunks.push(Buffer.from("\r\n"));
  }
  chunks.push(Buffer.from(`--${boundary}--\r\n`));
  return Buffer.concat(chunks);
}
const portIsClosed = (port: number) =>
  new Promise<boolean>((resolve) => {
    const socket = connect({ host: HOST, port });
    socket.once("connect", () => (socket.destroy(), resolve(false)));
    socket.once("error", () => resolve(true));
  });
let server: MockServer | undefined;
afterEach(async () => {
  await server?.close();
  server = undefined;
});
describe("Mock_Backend HTTP server", () => {
  it("answers a JSON GET and a PNG GET with CORS headers for the Frontend origin", async () => {
    server = await startMockServer({ port: 0, host: HOST });
    const customers = await call(server.port, "GET", "/customers");
    expect(customers.status).toBe(200);
    expect(customers.headers["content-type"]).toBe("application/json");
    expect(customers.headers["access-control-allow-origin"]).toBe("http://localhost:3000");
    expect(customers.headers["access-control-expose-headers"]).toBe("Content-Disposition, Content-Type");
    const names = (JSON.parse(customers.body.toString()) as { id: string }[]).map((c) => c.id);
    expect(names).toEqual(fixtures.customers.filter((c) => !c.deleted).map((c) => c.id));
    const image = await call(server.port, "GET", `/pages/${ids.page}/image`);
    expect(image.status).toBe(200);
    expect(image.headers["content-type"]).toBe("image/png");
    expect(new Uint8Array(image.body)).toEqual(pngBytes("page_image"));
    const proof = await call(server.port, "GET", `/reminders/${ids.reminderDraft}/proof?download=true`);
    expect(proof.headers["content-type"]).toBe("image/png");
    expect(proof.headers["content-disposition"]).toMatch(/^attachment; filename="reminder-cust-sana-proof.png"/);
  });
  it("parses a multipart upload with file, year and page_number", async () => {
    server = await startMockServer({ port: 0, host: HOST });
    const boundary = "----ghostkhata1234";
    const png = Buffer.from(pngBytes("page_image"));
    const body = multipart(boundary, [
      { name: "file", value: png, filename: "page.png", type: "image/png" },
      { name: "year", value: "2024" },
      { name: "page_number", value: "3" },
    ]);
    const res = await call(server.port, "POST", "/pages", {
      headers: { "Content-Type": `multipart/form-data; boundary=${boundary}` },
      body,
    });
    expect(res.status).toBe(201);
    expect(server.state.log.at(-1)).toMatchObject({
      method: "POST",
      path: "/pages",
      bodyKind: "form",
      body: { file: [{ filename: "page.png", contentType: "image/png", size: png.length }], year: ["2024"], page_number: ["3"] },
    });
    const bad = await call(server.port, "POST", "/pages", {
      headers: { "Content-Type": `multipart/form-data; boundary=${boundary}` },
      body: multipart(boundary, [{ name: "file", value: png, filename: "page.png", type: "image/png" }, { name: "year", value: "99" }]),
    });
    expect(bad.status).toBe(422);
  });
  it("answers the CORS preflight without exposing Retry-After", async () => {
    server = await startMockServer({ port: 0, host: HOST });
    const res = await call(server.port, "OPTIONS", "/pages", {
      headers: {
        Origin: "http://localhost:3000",
        "Access-Control-Request-Method": "POST",
        "Access-Control-Request-Headers": "content-type",
      },
    });
    expect(res.status).toBe(204);
    expect(res.headers["access-control-allow-origin"]).toBe("http://localhost:3000");
    expect(res.headers["access-control-allow-methods"]).toContain("POST");
    expect(res.headers["access-control-allow-methods"]).toContain("PATCH");
    expect(res.headers["access-control-allow-headers"]).toBe("Content-Type");
    expect(res.headers["access-control-expose-headers"]).not.toMatch(/retry-after/i);
  });
  it("returns 404 for a route the Backend does not have", async () => {
    server = await startMockServer({ port: 0, host: HOST });
    const res = await call(server.port, "GET", "/no-such-route");
    expect(res.status).toBe(404);
  });
  it("leaves no listener after close", async () => {
    const srv = await startMockServer({ port: 0, host: HOST });
    expect(await portIsClosed(srv.port)).toBe(false);
    await srv.close();
    expect(await portIsClosed(srv.port)).toBe(true);
  });
});
