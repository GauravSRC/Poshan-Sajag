import { describe, expect, it } from "vitest";
import fixtures from "./numparse.fixtures.json";
import { type Field, type Unit, parse, readbackHi } from "./numparse";

interface Case { text: string; field: Field | null; value: number | null; reason?: string; expect_field?: Field }

describe("Hindi number parser (shared fixtures with the backend)", () => {
  it("has at least 40 cases", () => { expect(fixtures.cases.length).toBeGreaterThanOrEqual(40); });

  for (const c of fixtures.cases as Case[]) {
    it(`${c.text} -> ${c.value ?? c.reason}`, () => {
      const r = parse(c.text, c.field);
      if (c.value === null) {
        expect(r.ok).toBe(false);
        expect(r.reason).toBe(c.reason);
      } else {
        expect(r.ok).toBe(true);
        expect(r.value).toBeCloseTo(c.value, 6);
        expect(r.confirm).toBe(true);
      }
      if (c.expect_field) expect(r.field).toBe(c.expect_field);
    });
  }

  for (const c of fixtures.readback) {
    it(`reads back ${c.value} ${c.unit}`, () => { expect(readbackHi(c.value, c.unit as Unit)).toBe(c.text); });
  }
});
