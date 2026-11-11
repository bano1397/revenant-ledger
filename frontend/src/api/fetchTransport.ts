import type { Transport } from "./transport";

/**
 * The live Transport and the only `fetch(` call in `src/`.
 *
 * The API_Client passes an AbortSignal in `init.signal` that fires on its
 * 30 s (60 s for uploads) timeout or on a caller abort. `credentials: "omit"`
 * means no cookie is ever sent or stored (Requirement 2.13).
 * `globalThis.fetch` is looked up per call so a test can replace it.
 */
export const fetchTransport: Transport = (url, init) => globalThis.fetch(url, { ...init, credentials: "omit" });
