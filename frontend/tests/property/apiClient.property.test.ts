import fc from "fast-check";
import { describe, expect, it } from "vitest";
import { z } from "zod";
import { createApiClient } from "../../src/api/client";
import { ApiError } from "../../src/api/errors";
import { buildQuery, loadAll, MAX_LIMIT } from "../../src/api/paging";
import type { Transport } from "../../src/api/transport";

const RUNS = { numRuns: 100 };
const Ok = z.object({ ok: z.boolean() });

const key = fc.stringMatching(/^[a-z]{1,8}$/);
const paisaKey = key.map((k) => `${k}_paisa`);
const validPaisa = fc.maxSafeInteger();
const invalidPaisa = fc.oneof(
  fc.double().filter((d) => !Number.isSafeInteger(d)), // decimals, NaN, ±Infinity
  fc.constantFrom(2 ** 53, -(2 ** 53), 1e21),
  fc.integer().map(String), // numeric strings
  fc.constantFrom(null, true, false, undefined),
  fc.constant({}),
);
const leaf = fc.oneof(fc.string(), fc.integer(), fc.double({ noNaN: true, noDefaultInfinity: true }), fc.boolean(), fc.constant(null));

/** A body tree whose `_paisa` keys may sit at any depth, in objects or inside arrays. */
const { body } = fc.letrec<{ node: unknown; body: Record<string, unknown> }>((tie) => ({
  node: fc.oneof({ depthSize: "small", withCrossShrink: true }, leaf, fc.array(tie("node"), { maxLength: 3 }), tie("body")),
  body: fc
    .tuple(
      fc.dictionary(key, tie("node"), { maxKeys: 3 }),
      fc.dictionary(paisaKey, fc.oneof({ arbitrary: validPaisa, weight: 4 }, { arbitrary: invalidPaisa, weight: 1 }), {
        maxKeys: 2,
      }),
    )
    .map(([plain, paisa]) => ({ ...plain, ...paisa })),
}));

/** Every `_paisa` value at any depth (Requirements 2.7, 2.8). */
function paisaValues(value: unknown): unknown[] {
  if (Array.isArray(value)) return value.flatMap(paisaValues);
  if (typeof value !== "object" || value === null) return [];
  return Object.entries(value).flatMap(([k, v]) => [...(k.endsWith("_paisa") ? [v] : []), ...paisaValues(v)]);
}

describe("API client (property)", () => {
  // Feature: haunted-ui, Property 5: Paisa guard
  // **Validates: Requirements 2.7, 2.8**
  it("Property 5: Paisa guard", async () => {
    await fc.assert(
      fc.asyncProperty(body, fc.constantFrom("POST", "PATCH", "PUT") as fc.Arbitrary<"POST" | "PATCH" | "PUT">, async (b, method) => {
        const sent: RequestInit[] = [];
        const transport: Transport = async (_url, init) => {
          sent.push(init);
          return Response.json({ ok: true });
        };
        const client = createApiClient({ getTransport: () => transport, baseUrl: "http://api.test" });
        const allSafe = paisaValues(b).every((v) => typeof v === "number" && Number.isSafeInteger(v));

        let error: unknown;
        try {
          await client.send(method, "/entries", b, Ok);
        } catch (e) {
          error = e;
        }
        if (!allSafe) {
          expect(error).toBeInstanceOf(ApiError);
          expect((error as ApiError).error_code).toBe("VALIDATION_ERROR");
          expect(sent).toHaveLength(0);
          return;
        }
        expect(error).toBeUndefined();
        expect(sent).toHaveLength(1);
        const wire = JSON.parse(sent[0].body as string) as unknown;
        const original = paisaValues(b) as number[];
        const onWire = paisaValues(wire);
        expect(onWire).toHaveLength(original.length);
        onWire.forEach((v, i) => {
          expect(Number.isSafeInteger(v)).toBe(true);
          expect(v).toBe(original[i] === 0 ? 0 : original[i]); // -0 serialises as 0
        });
      }),
      RUNS,
    );
  });

  // Feature: haunted-ui, Property 6: Query building and complete paging
  // **Validates: Requirements 2.11, 10.1**
  it("Property 6: buildQuery accepts a number iff it is a non-negative safe integer", () => {
    const value = fc.oneof(
      fc.string(),
      fc.boolean(),
      fc.constant(undefined),
      fc.maxSafeInteger(),
      fc.double(),
      fc.constantFrom(2 ** 53, -0, -1, 0.5, Number.NaN, Number.POSITIVE_INFINITY),
    );
    fc.assert(
      fc.property(fc.dictionary(fc.string({ minLength: 1 }), value, { maxKeys: 5 }), (params) => {
        const ok = Object.values(params).every(
          (v) => typeof v !== "number" || (Number.isSafeInteger(v) && v >= 0),
        );
        if (!ok) {
          expect(() => buildQuery(params)).toThrow(ApiError);
          try {
            buildQuery(params);
          } catch (e) {
            expect((e as ApiError).error_code).toBe("VALIDATION_ERROR");
          }
          return;
        }
        const query = buildQuery(params);
        const defined = Object.entries(params).filter(([, v]) => v !== undefined);
        expect(query === "").toBe(defined.length === 0);
        const parsed = [...new URLSearchParams(query.slice(1))];
        expect(parsed).toEqual(defined.map(([k, v]) => [k, String(v)]));
      }),
      RUNS,
    );
  });

  // Feature: haunted-ui, Property 6: Query building and complete paging
  // **Validates: Requirements 2.11, 10.1**
  it("Property 6: loadAll returns every item in order with bounded, non-negative requests", async () => {
    await fc.assert(
      fc.asyncProperty(fc.integer({ min: 0, max: 1000 }), fc.integer({ min: 1, max: MAX_LIMIT }), async (total, limit) => {
        const source = Array.from({ length: total }, (_, i) => ({ id: i }));
        const offsets: number[] = [];
        const result = await loadAll(async (l, offset) => {
          offsets.push(offset);
          return { items: source.slice(offset, offset + l), total, limit: l, offset };
        }, limit);
        expect(result.items).toEqual(source);
        expect(result.total).toBe(total);
        expect(offsets.length).toBeLessThanOrEqual(Math.ceil(total / limit) + 1);
        expect(offsets.every((o) => Number.isSafeInteger(o) && o >= 0)).toBe(true);
      }),
      RUNS,
    );
  });
});
