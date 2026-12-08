import { describe, expect, it } from "vitest";
import fixtures from "./fixtures.json";
import { interp, model, rawScore, scoreFeatures, sigmoid } from "./score";

interface Fixture {
  x: Array<number | null>;
  p_raw: number;
  p: number;
}

describe("on-device risk parity with the Python model", () => {
  const rows = (fixtures as { rows: Fixture[]; version: string }).rows;

  it("uses the same model version and feature order", () => {
    expect((fixtures as { version: string }).version).toBe(model.version);
    expect((fixtures as unknown as { features: string[] }).features).toEqual(model.features);
  });

  it("matches LightGBM on 1,000 snapshots (|dp| < 1e-6)", () => {
    expect(rows.length).toBe(1000);
    let worstRaw = 0;
    let worstCal = 0;
    for (const r of rows) {
      const pRaw = sigmoid(rawScore(model, r.x));
      const p = interp(pRaw, model.calibration.x, model.calibration.y);
      worstRaw = Math.max(worstRaw, Math.abs(pRaw - r.p_raw));
      worstCal = Math.max(worstCal, Math.abs(p - r.p));
    }
    expect(worstRaw).toBeLessThan(1e-6);
    expect(worstCal).toBeLessThan(1e-6);
  });

  it("scores a named feature record and bands it with the shipped cut-offs", () => {
    const first = rows[0] as Fixture;
    const named = Object.fromEntries(model.features.map((f, i) => [f, first.x[i] ?? null]));
    const out = scoreFeatures(named);
    expect(Math.abs(out.p - first.p)).toBeLessThan(1e-6);
    expect(["high", "medium", "low"]).toContain(out.band);
  });

  it("interpolates and clamps like numpy.interp", () => {
    expect(interp(-1, [0, 1], [0.1, 0.9])).toBe(0.1);
    expect(interp(2, [0, 1], [0.1, 0.9])).toBe(0.9);
    expect(interp(0.5, [0, 1], [0.1, 0.9])).toBeCloseTo(0.5, 12);
  });
});
