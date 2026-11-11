/** Result of matching a URL path against the app's client-side routes (Requirement 17.1). */
export type RouteMatch =
  | { name: "capture" }
  | { name: "review"; params: { pageId: string } }
  | { name: "customers" }
  | { name: "customer"; params: { customerId: string } }
  | { name: "reminders" }
  | { name: "reminder"; params: { reminderId: string } }
  | { name: "ask" }
  | { name: "reports" }
  | { name: "privacy" }
  | { name: "notFound" };

export type RouteName = RouteMatch["name"];

/** Route patterns in the form used by the router table. */
export const ROUTE_PATTERNS = {
  capture: "/",
  review: "/pages/:pageId",
  customers: "/customers",
  customer: "/customers/:customerId",
  reminders: "/reminders",
  reminder: "/reminders/:reminderId",
  ask: "/ask",
  reports: "/reports",
  privacy: "/privacy",
} as const;

const STATIC_ROUTES: Readonly<Record<string, RouteMatch>> = {
  "/": { name: "capture" },
  "/customers": { name: "customers" },
  "/reminders": { name: "reminders" },
  "/ask": { name: "ask" },
  "/reports": { name: "reports" },
  "/privacy": { name: "privacy" },
};

const NOT_FOUND: RouteMatch = { name: "notFound" };

function matchIdRoute(segments: readonly string[]): RouteMatch | undefined {
  if (segments.length !== 2) return undefined;
  const [section, id] = segments;
  if (id === undefined || id === "") return undefined;
  switch (section) {
    case "pages":
      return { name: "review", params: { pageId: id } };
    case "customers":
      return { name: "customer", params: { customerId: id } };
    case "reminders":
      return { name: "reminder", params: { reminderId: id } };
    default:
      return undefined;
  }
}

/**
 * Pure and total: every path resolves to exactly one known route or to notFound
 * (Requirements 1.9, 1.11, 17.1, 17.2). Matching is exact; a trailing "/" on a
 * non-root path does not match.
 */
export function matchRoute(path: string): RouteMatch {
  const staticMatch = Object.hasOwn(STATIC_ROUTES, path) ? STATIC_ROUTES[path] : undefined;
  if (staticMatch !== undefined) return staticMatch;
  if (!path.startsWith("/")) return NOT_FOUND;
  return matchIdRoute(path.slice(1).split("/")) ?? NOT_FOUND;
}
