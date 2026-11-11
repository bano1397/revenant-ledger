import { apiBaseUrl } from "../config/env";
import { createApiClient, type ApiClient } from "./client";
import { fetchTransport } from "./fetchTransport";
import type { Transport } from "./transport";

/**
 * The module-level transport registry. The app has one ApiClient; it asks
 * `currentTransport()` on every request, so Demo Mode (or a test) swaps the
 * transport with `setTransportProvider` and no live request can slip through
 * after the switch.
 */
let provider: (() => Transport) | null = null;

/** Install a transport provider; `null` restores the live `fetchTransport`. */
export function setTransportProvider(next: (() => Transport) | null): void {
  provider = next;
}

/** The installed provider (`null` = live), so Demo Mode can restore it on exit. */
export function transportProvider(): (() => Transport) | null {
  return provider;
}
export function currentTransport(): Transport {
  return provider ? provider() : fetchTransport;
}

let client: ApiClient | null = null;

/** The shared ApiClient used by the endpoint modules. */
export function apiClient(): ApiClient {
  client ??= createApiClient({ getTransport: currentTransport, baseUrl: apiBaseUrl() });
  return client;
}
