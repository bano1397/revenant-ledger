import fc from "fast-check";
import { describe, expect, it } from "vitest";
import { matchRoute, type RouteMatch } from "./routes";

describe("matchRoute", () => {
  it("matches each defined route", () => {
    expect(matchRoute("/")).toEqual({ name: "capture" });
    expect(matchRoute("/pages/p1")).toEqual({ name: "review", params: { pageId: "p1" } });
    expect(matchRoute("/customers")).toEqual({ name: "customers" });
    expect(matchRoute("/customers/7")).toEqual({ name: "customer", params: { customerId: "7" } });
    expect(matchRoute("/reminders")).toEqual({ name: "reminders" });
    expect(matchRoute("/reminders/r9")).toEqual({ name: "reminder", params: { reminderId: "r9" } });
    expect(matchRoute("/ask")).toEqual({ name: "ask" });
    expect(matchRoute("/reports")).toEqual({ name: "reports" });
    expect(matchRoute("/privacy")).toEqual({ name: "privacy" });
  });

  it("returns notFound for unknown paths", () => {
    for (const p of ["", "/pages", "/pages/", "/pages/a/b", "/customers/", "/nope", "ask", "/constructor", "/__proto__"]) {
      expect(matchRoute(p)).toEqual({ name: "notFound" });
    }
  });

  // Feature: haunted-ui, Property 3: Route resolution is total
  // **Validates: Requirements 1.9, 1.11, 17.1, 17.2**
  it("property: every path resolves to exactly one route or notFound", () => {
    // Independent oracle built from the route table in the design.
    const oracle = (path: string): RouteMatch => {
      const statics: Record<string, RouteMatch["name"]> = {
        "/": "capture",
        "/customers": "customers",
        "/reminders": "reminders",
        "/ask": "ask",
        "/reports": "reports",
        "/privacy": "privacy",
      };
      if (Object.hasOwn(statics, path)) return { name: statics[path] } as RouteMatch;
      const m = /^\/(pages|customers|reminders)\/([^/]+)$/.exec(path);
      if (m === null) return { name: "notFound" };
      const id = m[2] as string;
      if (m[1] === "pages") return { name: "review", params: { pageId: id } };
      if (m[1] === "customers") return { name: "customer", params: { customerId: id } };
      return { name: "reminder", params: { reminderId: id } };
    };

    const segment = fc.string({ maxLength: 8 });
    const known = fc.constantFrom("", "pages", "customers", "reminders", "ask", "reports", "privacy", "x");
    const structured = fc
      .array(fc.oneof(known, segment), { maxLength: 4 })
      .chain((parts) => fc.constantFrom("/" + parts.join("/"), parts.join("/"), "/" + parts.join("/") + "/"));
    const path = fc.oneof(fc.string(), structured);

    fc.assert(
      fc.property(path, (p) => {
        let result: RouteMatch | undefined;
        expect(() => {
          result = matchRoute(p);
        }).not.toThrow();
        expect(result).toEqual(oracle(p));
      }),
      { numRuns: 300 },
    );
  });
});
