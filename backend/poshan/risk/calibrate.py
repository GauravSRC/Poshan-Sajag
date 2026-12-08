"""Probability calibration persisted as breakpoints, applied with numpy.interp at runtime.

Fitting uses centred isotonic regression (Oron & Flournoy, 2017): pool-adjacent-violators gives the
monotone step function, then each pooled block is represented by one point at the weighted mean of
its raw scores. Linear interpolation between those points keeps the map monotone and calibrated while
avoiding large plateaus, so children with different raw scores keep their order on the worker's list.
Fitting needs only numpy; applying needs only numpy.interp.
"""

from __future__ import annotations

from typing import Any

import numpy as np

P_MIN = 0.002


def fit(raw: np.ndarray, y: np.ndarray, weight: np.ndarray | None = None) -> dict[str, list[float]]:
    x = np.asarray(raw, dtype=float)
    t = np.asarray(y, dtype=float)
    w = np.ones_like(x) if weight is None else np.asarray(weight, dtype=float)
    order = np.argsort(x, kind="mergesort")
    x, t, w = x[order], t[order], w[order]
    # collapse identical raw scores first so ties always land in one block
    ux, inv = np.unique(x, return_inverse=True)
    sw = np.bincount(inv, weights=w)
    swy = np.bincount(inv, weights=w * t)
    swx = np.bincount(inv, weights=w * x)
    # pool adjacent violators: blocks of [sum w*y, sum w, sum w*x, min x, max x]
    blocks: list[list[float]] = []
    for i in range(len(ux)):
        blocks.append([swy[i], sw[i], swx[i], ux[i], ux[i]])
        while len(blocks) > 1 and blocks[-2][0] / blocks[-2][1] >= blocks[-1][0] / blocks[-1][1]:
            b = blocks.pop()
            a = blocks[-1]
            a[0] += b[0]
            a[1] += b[1]
            a[2] += b[2]
            a[4] = b[4]
    xs = [b[2] / b[1] for b in blocks]
    # never state certainty: keep probabilities inside [P_MIN, 1 - P_MIN]
    ys = [min(max(b[0] / b[1], P_MIN), 1 - P_MIN) for b in blocks]
    # flat beyond the outermost block centres
    xs = [blocks[0][3], *xs, blocks[-1][4]]
    ys = [ys[0], *ys, ys[-1]]
    keep = [0] + [i for i in range(1, len(xs)) if xs[i] > xs[i - 1]]
    return {"x": [round(float(xs[i]), 10) for i in keep], "y": [round(float(ys[i]), 10) for i in keep],
            "method": "centred isotonic regression"}  # type: ignore[dict-item]


def apply(cal: dict[str, Any], raw: np.ndarray | float) -> np.ndarray:
    return np.interp(np.asarray(raw, dtype=float), np.asarray(cal["x"], dtype=float),
                     np.asarray(cal["y"], dtype=float))


def ece(p: np.ndarray, y: np.ndarray, bins: int = 15) -> float:
    """Expected calibration error with equal-width bins over [0, 1]."""
    p = np.asarray(p, dtype=float)
    y = np.asarray(y, dtype=float)
    idx = np.minimum((p * bins).astype(int), bins - 1)
    total = 0.0
    for b in range(bins):
        m = idx == b
        if m.any():
            total += m.sum() * abs(p[m].mean() - y[m].mean())
    return float(total / len(p))


def reliability(p: np.ndarray, y: np.ndarray, bins: int = 15) -> list[dict[str, float]]:
    p = np.asarray(p, dtype=float)
    y = np.asarray(y, dtype=float)
    idx = np.minimum((p * bins).astype(int), bins - 1)
    out = []
    for b in range(bins):
        m = idx == b
        if m.any():
            out.append({"bin": b, "lo": round(b / bins, 4), "hi": round((b + 1) / bins, 4), "n": int(m.sum()),
                        "mean_pred": round(float(p[m].mean()), 4), "observed": round(float(y[m].mean()), 4)})
    return out
