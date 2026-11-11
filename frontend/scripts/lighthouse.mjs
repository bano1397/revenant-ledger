#!/usr/bin/env node
/**
 * `npm run lighthouse` (Requirement 19).
 *
 * 1. Refuses to start if port 3000 or 8787 is in use.
 * 2. Builds with VITE_API_URL=http://localhost:8787 and VITE_DEMO_MODE=false.
 * 3. Starts the Mock_Backend (tsx, port 8787) and `vite preview` on port 3000,
 *    each in its own process group, and polls both for up to 30 s.
 * 4. For each Language launches Chrome with chrome-launcher (`--lang=ur-PK` or
 *    `--lang=en-US`; the Playwright Chromium if no system Chrome), checks the app
 *    picked that Language, then runs Lighthouse (accessibility only, mobile 360x640,
 *    Android user agent, 120 s limit) on the 7 routes: 14 runs.
 * 5. Prints `screen | language | score` per run and the README Markdown rows, then
 *    the failed audits of every run below 90; exits 1 if any score is below 90.
 * On a failed step (build, readiness, a run over 120 s, a request to another host)
 * it prints which step failed, prints no score and exits 1. Child processes and
 * Chrome are always stopped, and the script checks ports 3000 and 8787 are free.
 */
import { spawn } from "node:child_process";
import { existsSync } from "node:fs";
import net from "node:net";
import path from "node:path";
import { fileURLToPath } from "node:url";
import * as chromeLauncher from "chrome-launcher";
import lighthouse from "lighthouse";
import {
  FRONTEND_PORT,
  FRONTEND_URL,
  LANGUAGES,
  MOCK_PORT,
  MOCK_URL,
  READY_TIMEOUT_MS,
  RUN_TIMEOUT_MS,
  buildRunMatrix,
  chromeFlags,
  disallowedRequests,
  lighthouseFlags,
  runResult,
  summarise,
} from "./lighthouse-lib.mjs";

const STOP_TIMEOUT_MS = 5_000;
const LOOPBACK_HOSTS = ["127.0.0.1", "::1"];

const frontendRoot = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const bin = (name) => path.join(frontendRoot, "node_modules", ".bin", name);

/** @type {Set<import("node:child_process").ChildProcess>} */
const children = new Set();
/** @type {Set<import("chrome-launcher").LaunchedChrome>} */
const chromes = new Set();

const log = (msg) => process.stdout.write(`[lighthouse] ${msg}\n`);
const fail = (msg) => process.stderr.write(`[lighthouse] error: ${msg}\n`);
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

/** A failure of one named step (Requirement 19.4). */
class StepError extends Error {
  constructor(step, message) {
    super(`step "${step}" failed: ${message}`);
    this.step = step;
  }
}

// ------------------------------------------------------------------ ports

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

function killChromeNow(chrome) {
  try {
    if (chrome.pid) process.kill(-chrome.pid, "SIGKILL");
  } catch {
    try {
      chrome.process?.kill("SIGKILL");
    } catch {
      // Already gone.
    }
  }
}

/** Synchronous kill of everything, safe inside an `exit` handler. */
function killAllNow() {
  for (const chrome of chromes) killChromeNow(chrome);
  for (const child of children) killGroup(child, "SIGKILL");
}

async function stopChrome(chrome) {
  chromes.delete(chrome);
  try {
    await Promise.race([chrome.kill(), sleep(STOP_TIMEOUT_MS)]);
  } catch {
    // Fall through to the hard kill.
  }
  killChromeNow(chrome);
}

let stopping;
/** Stops Chrome and both servers, then checks ports 3000 and 8787 are free. */
function stopAll() {
  stopping ??= (async () => {
    for (const chrome of [...chromes]) await stopChrome(chrome);
    const running = [...children];
    for (const child of running) killGroup(child, "SIGTERM");
    const deadline = Date.now() + STOP_TIMEOUT_MS;
    while (running.some((c) => c.exitCode === null && c.signalCode === null) && Date.now() < deadline) await sleep(50);
    for (const child of running) killGroup(child, "SIGKILL");
    let clean = true;
    for (const port of [FRONTEND_PORT, MOCK_PORT]) {
      for (let i = 0; i < 40 && (await anyListener(port)); i++) await sleep(50);
      if (await anyListener(port)) {
        fail(`a process still listens on port ${port} after the run`);
        clean = false;
      }
    }
    if (clean) log(`stopped Chrome, the Mock_Backend and the preview server; nothing listens on ports ${FRONTEND_PORT} or ${MOCK_PORT}`);
    return clean;
  })();
  return stopping;
}

/** Polls `url` until it answers with any HTTP status within 30 s. */
async function waitForHttp(step, url, child) {
  const deadline = Date.now() + READY_TIMEOUT_MS;
  while (Date.now() < deadline) {
    if (child.exitCode !== null || child.signalCode !== null) throw new StepError(step, "the process exited before it was ready");
    try {
      await fetch(url, { signal: AbortSignal.timeout(1000) });
      return;
    } catch {
      await sleep(200);
    }
  }
  throw new StepError(step, `no response at ${url} within ${READY_TIMEOUT_MS / 1000} s`);
}

/** Rejects with a StepError if `promise` does not settle within `ms`. */
function withTimeout(promise, ms, step) {
  let timer;
  const timeout = new Promise((_, reject) => {
    timer = setTimeout(() => reject(new StepError(step, `did not complete within ${ms / 1000} s`)), ms);
  });
  return Promise.race([promise, timeout]).finally(() => clearTimeout(timer));
}

// ------------------------------------------------------------------ Chrome

/** System Chrome if chrome-launcher finds one, otherwise the Playwright Chromium. */
async function chromePath() {
  try {
    const [found] = chromeLauncher.Launcher.getInstallations();
    if (found) return found;
  } catch {
    // No system Chrome; fall back below.
  }
  const { chromium } = await import("@playwright/test");
  if (!existsSync(chromium.executablePath())) {
    log("installing the Playwright Chromium browser");
    const code = await run(bin("playwright"), ["install", "chromium"]);
    if (code !== 0) throw new StepError("Chrome", "no system Chrome and the Playwright Chromium could not be installed");
  }
  return chromium.executablePath();
}

/** Opens `url` in a new tab over CDP and returns `<html lang>` once the app has set it. */
async function documentLang(port, url) {
  const res = await fetch(`http://127.0.0.1:${port}/json/new?${encodeURI(url)}`, { method: "PUT" });
  const target = await res.json();
  try {
    const ws = new WebSocket(target.webSocketDebuggerUrl);
    await new Promise((resolve, reject) => {
      ws.onopen = resolve;
      ws.onerror = () => reject(new Error("CDP connection failed"));
    });
    let id = 0;
    const evaluate = (expression) =>
      new Promise((resolve) => {
        const msgId = ++id;
        ws.onmessage = (event) => {
          const msg = JSON.parse(String(event.data));
          if (msg.id === msgId) resolve(msg.result?.result?.value);
        };
        ws.send(JSON.stringify({ id: msgId, method: "Runtime.evaluate", params: { expression, returnByValue: true } }));
      });
    let lang;
    for (let i = 0; i < 50; i++) {
      const ready = await evaluate("!!document.querySelector('#root')?.children.length");
      lang = await evaluate("document.documentElement.lang");
      if (ready) break;
      await sleep(200);
    }
    ws.close();
    return lang;
  } finally {
    await fetch(`http://127.0.0.1:${port}/json/close/${target.id}`).catch(() => undefined);
  }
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

async function measure() {
  const matrix = buildRunMatrix();
  const executable = await chromePath();
  const results = [];
  for (const lang of LANGUAGES) {
    const chrome = await withTimeout(
      chromeLauncher.launch({ chromePath: executable, chromeFlags: chromeFlags(lang.chromeLang) }),
      READY_TIMEOUT_MS,
      `launch Chrome (${lang.language})`,
    );
    chromes.add(chrome);
    try {
      const seen = await withTimeout(documentLang(chrome.port, `${FRONTEND_URL}/`), READY_TIMEOUT_MS, `language check (${lang.language})`);
      if (seen !== lang.docLang) {
        throw new StepError(`language check (${lang.language})`, `--lang=${lang.chromeLang} gave <html lang="${seen}">, expected "${lang.docLang}"`);
      }
      for (const runSpec of matrix.filter((r) => r.language === lang.language)) {
        const step = `Lighthouse run ${runSpec.screen} (${runSpec.language}) ${runSpec.path}`;
        log(`running ${runSpec.screen} | ${runSpec.language} | ${runSpec.url}`);
        const result = await withTimeout(lighthouse(runSpec.url, lighthouseFlags(chrome.port)), RUN_TIMEOUT_MS, step);
        const lhr = result?.lhr;
        if (!lhr) throw new StepError(step, "Lighthouse returned no result");
        if (lhr.runtimeError) throw new StepError(step, `${lhr.runtimeError.code}: ${lhr.runtimeError.message}`);
        const offHost = disallowedRequests(lhr);
        if (offHost.length) throw new StepError(step, `requests to a host other than the Frontend and the Mock_Backend: ${offHost.join(", ")}`);
        const r = runResult(runSpec, lhr);
        if (r.score === null) throw new StepError(step, "no accessibility score in the result");
        results.push(r);
      }
    } finally {
      await stopChrome(chrome);
    }
  }
  return results;
}

async function main() {
  for (const [port, name] of [
    [FRONTEND_PORT, "Frontend preview"],
    [MOCK_PORT, "Mock_Backend"],
  ]) {
    if (await portInUse(port)) {
      fail(`port ${port} (${name}) is already in use. Stop the process that uses it and run again.`);
      return 1;
    }
  }
  let code = 1;
  try {
    log(`building with VITE_API_URL=${MOCK_URL} and VITE_DEMO_MODE=false`);
    const built = await run(bin("vite"), ["build"], { VITE_API_URL: MOCK_URL, VITE_DEMO_MODE: "false" });
    if (built !== 0) throw new StepError("build", `vite build exited with code ${built}`);

    const mock = startServer("mock", bin("tsx"), ["tests/mock-backend/server.ts"]);
    const preview = startServer("preview", bin("vite"), ["preview", "--port", String(FRONTEND_PORT), "--strictPort"]);
    await Promise.all([
      waitForHttp("Mock_Backend readiness", `${MOCK_URL}/balances`, mock),
      waitForHttp("preview server readiness", `${FRONTEND_URL}/`, preview),
    ]);
    log("Mock_Backend and preview server are ready");

    const results = await measure();
    const summary = summarise(results);
    process.stdout.write(`\nscreen | language | score\n${summary.lines.join("\n")}\n`);
    process.stdout.write(`\nREADME rows:\n${summary.markdown.join("\n")}\n`);
    if (summary.failureLines.length) {
      process.stdout.write(`\nRuns below 90 and their failed audits:\n${summary.failureLines.join("\n")}\n`);
    }
    code = summary.ok ? 0 : 1;
    log(summary.ok ? "all 14 scores are 90 or higher" : `${summary.failures.length} of ${results.length} runs scored below 90`);
  } catch (err) {
    fail(err instanceof Error ? err.message : String(err));
    fail("no score is reported because a step failed");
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
