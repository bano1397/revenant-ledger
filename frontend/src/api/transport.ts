/**
 * The seam under the API_Client. It has the same shape as `fetch`, so live
 * traffic (fetchTransport), Demo Mode (demoTransport) and tests (the
 * Mock_Backend transport) all go through one parsing and error path.
 */
export type Transport = (url: string, init: RequestInit) => Promise<Response>;
