#!/usr/bin/env node
/**
 * `npm run test:e2e` (Requirements 18.9, 18.13, 18.14).
 *
 * 1. Refuses to start if port 3000 is in use (exit 1, message names port 3000,
 *    Playwright is not run).
 * 2. Builds with VITE_API_URL=http://localhost:8787 and VITE_DEMO_MODE=false.
 * 3. Starts the Mock_Backend (tsx, port 8787) and `vite preview` on port 3000,
 *    each in its own process group, and waits until both answer.
 * 4. Installs the Playwright Chromium browser if it is missing.
 * 5. Runs `playwright test` and exits with its code.
 * In `finally` and on SIGINT, SIGTERM and exit, both process groups are killed
 * and the script checks that nothing listens on port 3000 any more.
 */
import { spawn } from "node:child_process";
import { existsSync } from "node:fs";
import net from "node:net";
import path from "node:path";
import { fileURLToPath } from "node:url";

const FRONTEND_PORT = 3000;
const MOCK_PORT = 8787;
const MOCK_URL = `http://localhost:${MOCK_PORT}`;
const FRONTEND_URL = `http://localhost:${FRONTEND_PORT}`;
const READY_TIMEOUT_MS = 30_000;
const STOP_TIMEOUT_MS = 5_000;
/** Loopback addresses `localhost` may resolve to; a listener on either counts. */
const LOOPBACK_HOSTS = ["127.0.0.1", "::1"];

const frontendRoot = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const bin = (name) => path.join(frontendRoot, "node_modules", ".bin", name);

/** @type {Set<import("node:child_process").ChildProcess>} */
const children = new Set();
const log = (msg) => process.stdout.write(`[e2e] ${msg}\n`);
const fail = (msg) => process.stderr.write(`[e2e] error: ${msg}\n`);
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

// ------------------------------------------------------------------ ports

/** True if a TCP connection to host:port is accepted. */
function accepts(host, port) {
  return new Promise((resolve) => {
    const socket = net.connect({ host, port });
    const done = (result) => {
      socket.destroy();
      resolve(result);
    };
    socket.setTimeout(1000, () => done(false));
    socket.once("connect", () => done(true));
    socket.once("error", () => done(false));
  });
}

/** True if this process can bind `port` on `host` (an unsupported address family counts as free). */
function canListen(host, port) {
  return new Promise((resolve) => {
    const server = net.createServer();
    server.unref();
    server.once("error", (err) => resolve(err.code === "EADDRNOTAVAIL" || err.code === "EAFNOSUPPORT"));
    server.listen({ host, port, exclusive: true }, () => server.close(() => resolve(true)));
  });
}

async function portInUse(port) {
  for (const host of LOOPBACK_HOSTS) if (await accepts(host, port)) return true;
  for (const host of LOOPBACK_HOSTS) if (!(await canListen(host, port))) return true;
  return false;
}

async function anyListener(port) {
  for (const host of LOOPBACK_HOSTS) if (await accepts(host, port)) return true;
  return false;
}

// ------------------------------------------------------------------ processes

/** Runs a command to completion with inherited stdio; resolves with its exit code. */
function run(cmd, args, env = {}) {
  return new Promise((resolve) => {
    const child = spawn(cmd, args, { cwd: frontendRoot, stdio: "inherit", env: { ...process.env, ...env } });
    children.add(child);
    child.once("error", (err) => {
      fail(`${path.basename(cmd)} could not start: ${err.message}`);
      children.delete(child);
      resolve(1);
    });
    child.once("exit", (code, signal) => {
      children.delete(child);
      resolve(code ?? (signal ? 1 : 0));
    });
  });
}

/** Starts a long-running server in its own process group so the whole group can be killed. */
function startServer(label, cmd, args) {
  const child = spawn(cmd, args, { cwd: frontendRoot, stdio: ["ignore", "pipe", "pipe"], detached: true, env: process.env });
  children.add(child);
  const prefix = (chunk) =>
    chunk
      .toString()
      .split("\n")
      .filter((l) => l.trim() !== "")
      .map((l) => `[${label}] ${l}\n`)
      .join("");
  child.stdout.on("data", (c) => process.stdout.write(prefix(c)));
  child.stderr.on("data", (c) => process.stderr.write(prefix(c)));
  child.once("exit", () => children.delete(child));
  return child;
}

function killGroup(child, signal) {
  if (child.pid === undefined || child.exitCode !== null || child.signalCode !== null) return;
  try {
    process.kill(-child.pid, signal);
  } catch {
    try {
      child.kill(signal);
    } catch {
      // Already gone.
    }
  }
}

/** Synchronous kill of every child group, safe inside an `exit` handler. */
function killAllNow() {
  for (const child of children) killGroup(child, "SIGKILL");
}

let stopping;
/** SIGTERM to every child group, SIGKILL after a grace period, then check port 3000 is free. */
function stopAll() {
  stopping ??= (async () => {
    const running = [...children];
    for (const child of running) killGroup(child, "SIGTERM");
    const deadline = Date.now() + STOP_TIMEOUT_MS;
    while (running.some((c) => c.exitCode === null && c.signalCode === null) && Date.now() < deadline) await sleep(50);
    for (const child of running) killGroup(child, "SIGKILL");
    for (let i = 0; i < 40 && (await anyListener(FRONTEND_PORT)); i++) await sleep(50);
    if (await anyListener(FRONTEND_PORT)) {
      fail(`a process still listens on port ${FRONTEND_PORT} after the run`);
      return false;
    }
    log(`stopped the Mock_Backend and the preview server; nothing listens on port ${FRONTEND_PORT}`);
    return true;
  })();
  return stopping;
}

/** Polls `url` until it answers with any HTTP status, or fails if `child` exits first. */
async function waitForHttp(label, url, child) {
  const deadline = Date.now() + READY_TIMEOUT_MS;
  while (Date.now() < deadline) {
    if (child.exitCode !== null || child.signalCode !== null) throw new Error(`${label} exited before it was ready`);
    try {
      await fetch(url, { signal: AbortSignal.timeout(1000) });
      return;
    } catch {
      await sleep(200);
    }
  }
  throw new Error(`${label} did not answer at ${url} within ${READY_TIMEOUT_MS / 1000} s`);
}

async function ensureChromium() {
  const { chromium } = await import("@playwright/test");
  if (existsSync(chromium.executablePath())) return;
  log("installing the Playwright Chromium browser");
  const code = await run(bin("playwright"), ["install", "chromium"]);
  if (code !== 0) throw new Error("the Playwright Chromium browser could not be installed");
}

// ------------------------------------------------------------------ main

process.on("exit", killAllNow);
for (const [signal, code] of [
  ["SIGINT", 130],
  ["SIGTERM", 143],
]) {
  process.once(signal, () => {
    fail(`interrupted by ${signal}; stopping child processes`);
    void stopAll().finally(() => process.exit(code));
  });
}

async function main() {
  if (await portInUse(FRONTEND_PORT)) {
    fail(`port ${FRONTEND_PORT} is already in use. Stop the process that uses port ${FRONTEND_PORT} and run again.`);
    return 1;
  }
  if (await portInUse(MOCK_PORT)) {
    fail(`port ${MOCK_PORT} (Mock_Backend) is already in use. Stop the process that uses it and run again.`);
    return 1;
  }
  let code = 1;
  try {
    await ensureChromium();
    log(`building with VITE_API_URL=${MOCK_URL} and VITE_DEMO_MODE=false`);
    const built = await run(bin("vite"), ["build"], { VITE_API_URL: MOCK_URL, VITE_DEMO_MODE: "false" });
    if (built !== 0) throw new Error("vite build failed");

    const mock = startServer("mock", bin("tsx"), ["tests/mock-backend/server.ts"]);
    const preview = startServer("preview", bin("vite"), ["preview", "--port", String(FRONTEND_PORT), "--strictPort"]);
    await Promise.all([
      waitForHttp("Mock_Backend", `${MOCK_URL}/balances`, mock),
      waitForHttp("vite preview", `${FRONTEND_URL}/`, preview),
    ]);
    log("Mock_Backend and preview server are ready; running Playwright");
    code = await run(bin("playwright"), ["test"]);
  } catch (err) {
    fail(err instanceof Error ? err.message : String(err));
    code = 1;
  } finally {
    const clean = await stopAll();
    if (!clean && code === 0) code = 1;
  }
  return code;
}

main().then(
  (code) => process.exit(code),
  (err) => {
    fail(err instanceof Error ? (err.stack ?? err.message) : String(err));
    void stopAll().finally(() => process.exit(1));
  },
);
