import { apiBaseUrl } from "../config/env";

/**
 * True for a Backend path such as `/pages/p1/rows/r1/crop`: starts with one
 * `/`, no scheme, no `//` host and no backslash, so joining it to the
 * API_Base_URL can never point at another host (Requirement 2.1).
 */
export function isApiPath(path: string): boolean {
  return path.startsWith("/") && !path.startsWith("//") && !path.includes("\\");
}

/** API_Base_URL + path (F2: `crop_url` and `proof_url` are paths). */
export function resolveApiUrl(path: string, baseUrl: string = apiBaseUrl()): string {
  if (!isApiPath(path)) throw new TypeError(`Not a Backend path: ${path}`);
  return baseUrl + path;
}

/** `/a/${x}/b`, with every interpolated value URL-encoded as one path segment. */
export function apiPath(strings: TemplateStringsArray, ...values: (string | number)[]): string {
  return strings.reduce((out, part, i) => out + part + (i < values.length ? encodeURIComponent(String(values[i])) : ""), "");
}

export type ImageResolver = (path: string) => string;

let imageResolver: ImageResolver | null = null;

/**
 * Demo Mode installs a resolver that maps Backend image paths to bundled
 * assets; `null` restores the live rule.
 */
export function setImageResolver(resolver: ImageResolver | null): void {
  imageResolver = resolver;
}

/** The installed resolver (`null` = live), so Demo Mode can restore it on exit. */
export function currentImageResolver(): ImageResolver | null {
  return imageResolver;
}
/** The `<img src>` for a Backend image path (page photo, line crop, proof). */
export function resolveImageUrl(path: string): string {
  return imageResolver ? imageResolver(path) : resolveApiUrl(path);
}
