// On-device 60-day risk: evaluates the exported LightGBM trees, then applies the same calibration
// breakpoints as the API. Used offline only; the result is labelled "ऑफ़लाइन अनुमान".
import modelJson from "./model.json";

export interface Tree {
  root: number[];
  f: number[]; // split feature index
  t: number[]; // threshold (go left when value <= threshold)
  d: number[]; // 1 = missing values go left
  m: number[]; // missing type: 0 none (NaN -> 0), 1 zero, 2 NaN
  l: number[]; // child index; negative = leaf ~index
  r: number[];
  v: number[]; // leaf values
}

export interface RiskModel {
  version: string;
  features: string[];
  objective: string;
  calibration: { x: number[]; y: number[] };
  thresholds: { rising: number; watch: number; uncertainty_band: number };
  trees: Tree[];
}

export const model = modelJson as RiskModel;

const at = (a: number[], i: number): number => a[i] as number;

export function rawScore(m: RiskModel, x: Array<number | null>): number {
  let total = 0;
  for (const tr of m.trees) {
    let node = at(tr.root, 0);
    while (node >= 0) {
      const v = x[at(tr.f, node)];
      let fv = v === null || v === undefined ? Number.NaN : v;
      const mt = at(tr.m, node);
      if (Number.isNaN(fv) && mt !== 2) fv = 0;
      if ((mt === 1 && Math.abs(fv) <= 1e-35) || (mt === 2 && Number.isNaN(fv))) {
        node = at(tr.d, node) ? at(tr.l, node) : at(tr.r, node);
      } else {
        node = fv <= at(tr.t, node) ? at(tr.l, node) : at(tr.r, node);
      }
    }
    total += at(tr.v, ~node);
  }
  return total;
}

export const sigmoid = (z: number): number => 1 / (1 + Math.exp(-z));

/** numpy.interp: linear between breakpoints, clamped at both ends. */
export function interp(v: number, xs: number[], ys: number[]): number {
  const n = xs.length;
  if (v <= at(xs, 0)) return at(ys, 0);
  if (v >= at(xs, n - 1)) return at(ys, n - 1);
  let lo = 0;
  let hi = n - 1;
  while (hi - lo > 1) {
    const mid = (lo + hi) >> 1;
    if (at(xs, mid) <= v) lo = mid;
    else hi = mid;
  }
  const x0 = at(xs, lo);
  const x1 = at(xs, hi);
  return at(ys, lo) + ((v - x0) * (at(ys, hi) - at(ys, lo))) / (x1 - x0);
}

export interface OfflineRisk {
  pRaw: number;
  p: number;
  band: "high" | "medium" | "low";
  version: string;
}

export function scoreFeatures(features: Record<string, number | null | undefined>, m: RiskModel = model): OfflineRisk {
  const x = m.features.map((f) => {
    const v = features[f];
    return v === undefined || v === null || Number.isNaN(v) ? null : v;
  });
  const pRaw = sigmoid(rawScore(m, x));
  const p = interp(pRaw, m.calibration.x, m.calibration.y);
  const band = p >= m.thresholds.rising ? "high" : p >= m.thresholds.watch ? "medium" : "low";
  return { pRaw, p, band, version: m.version };
}
