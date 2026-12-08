import { readFileSync } from "node:fs";
import { join } from "node:path";
import { beforeAll, describe, expect, it } from "vitest";
import type { AnthroInstance } from "@flame-cai/anthro";
import fixtures from "./fixtures.json";
import { type Prior, type Sex, classify, dqCheck, loadAnthro, setWfaTable, zscores } from "./growth";

const WHO = join(__dirname, "..", "..", "..", "public", "who");
let a: AnthroInstance;

beforeAll(async () => {
  a = await loadAnthro(async (f) => JSON.parse(readFileSync(join(WHO, f), "utf-8")));
  setWfaTable(JSON.parse(readFileSync(join(WHO, "day_wfa.json"), "utf-8")));
});

const close = (x: number | null, y: number | null) => {
  if (y === null) expect(x).toBeNull();
  else expect(Math.abs((x ?? Number.NaN) - y)).toBeLessThanOrEqual(0.0011); // both sides round to 3 dp
};

describe("on-device z-scores match the API (Python anthro)", () => {
  it.each(fixtures.z.map((c, i) => [i, c] as const))("case %i", (_, c) => {
    const z = zscores(a, c.sex as Sex, c.dob, c.on, c.weight_kg, c.height_cm, c.muac_mm);
    close(z.waz, c.waz); close(z.haz, c.haz); close(z.whz, c.whz); close(z.muacz, c.muacz);
    expect(z.flags).toEqual(c.flags);
  });
});

describe("on-device data-quality guard matches the API", () => {
  it.each(fixtures.dq.map((c, i) => [i, c] as const))("case %i", (_, c) => {
    const r = dqCheck(a, c.sex as Sex, c.dob, c.reading, c.history as Prior[], fixtures.today);
    expect(r.status).toBe(c.status);
    expect(r.codes).toEqual(c.codes);
    expect(r.would_be_sam).toBe(c.would_be_sam);
    expect(r.confirm_today).toBe(c.confirm_today);
    expect(r.suggested).toEqual(c.suggested);
    // z-scores inside messages are rounded to 3 dp on each side; compare them at 2 dp
    const dp2 = (m: string) => m.replace(/-?\d+\.\d+/g, (n) => Number(n).toFixed(2));
    expect(r.issues.map((i) => dp2(i.message_hi))).toEqual(c.messages_hi.map(dp2));
  });

  it("gives Kabir's re-weigh prompt word for word", () => {
    expect(fixtures.dq[0]!.messages_hi[0]).toBe("पिछले महीने 8.4 किलो था — 1.2 किलो कम। कृपया दोबारा तौलें।");
  });
});

describe("on-device safety rules match the API", () => {
  it.each(fixtures.safety.map((c, i) => [i, c] as const))("case %i", (_, c) => {
    const s = classify(c.age_months, c.whz, c.waz, c.muac_mm, c.oedema);
    expect(s.status).toBe(c.status);
    expect(s.tier).toBe(c.tier);
    expect(s.codes).toEqual(c.codes);
  });
});
