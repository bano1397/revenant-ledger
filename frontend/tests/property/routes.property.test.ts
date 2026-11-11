import fc from "fast-check";
import { describe, expect, it } from "vitest";
import { matchRoute, type RouteMatch } from "../../src/routes";

/** Independent model of the nine routes in Requirement 17.1. */
const STATIC: Record<string, RouteMatch> = {
  "/": { name: "capture" },
  "/customers": { name: "customers" },
  "/reminders": { name: "reminders" },
  "/ask": { name: "ask" },
  "/reports": { name: "reports" },
  "/privacy": { name: "privacy" },
};

function expected(path: string): RouteMatch {
  if (Object.hasOwn(STATIC, path)) return STATIC[path] as RouteMatch;
  const m = /^\/(pages|customers|reminders)\/([^/]+)$/.exec(path);
  if (m === null) return { name: "notFound" };
  const [, section, id] = m as unknown as [string, string, string];
  if (section === "pages") return { name: "review", params: { pageId: id } };
  if (section === "customers") return { name: "customer", params: { customerId: id } };
  return { name: "reminder", params: { reminderId: id } };
}

const NAMES = new Set([
  "capture", "review", "customers", "customer", "reminders", "reminder", "ask", "reports", "privacy", "notFound",
]);

const segment = fc.string({ minLength: 1, maxLength: 12 }).filter((s) => !s.includes("/"));
const knownPath = fc.oneof(
  fc.constantFrom(...Object.keys(STATIC)),
  fc.tuple(fc.constantFrom("pages", "customers", "reminders"), segment).map(([s, id]) => `/${s}/${id}`),
);
/** Near misses: known paths with trailing slashes, extra segments, empty ids, case changes or prefixes. */
const nearMiss = fc
  .tuple(knownPath, fc.constantFrom("/", "//", "/x", "?q=1", "#h", " ", "upper", "noSlash", "double"))
  .map(([p, change]) => {
    if (change === "upper") return p.toUpperCase();
    if (change === "noSlash") return p.slice(1);
    if (change === "double") return "/" + p;
    return p + change;
  });
const anyPath = fc.oneof(
  knownPath,
  nearMiss,
  fc.constantFrom("/pages", "/pages/", "/customers/", "/reminders//", "", "constructor", "/toString", "/__proto__"),
  fc.array(fc.oneof(segment, fc.constant("")), { maxLength: 4 }).map((parts) => "/" + parts.join("/")),
  fc.string(),
);

describe("routes", () => {
  // Feature: haunted-ui, Property 3: Route resolution is total
  // **Validates: Requirements 1.9, 1.11, 17.1, 17.2**
  it("Property 3: Route resolution is total", () => {
    fc.assert(
      fc.property(anyPath, (path) => {
        const result = matchRoute(path);
        expect(NAMES.has(result.name)).toBe(true);
        expect(result).toEqual(expected(path));
      }),
      { numRuns: 500 },
    );
  });
});
