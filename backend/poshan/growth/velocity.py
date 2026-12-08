"""Growth-trajectory summaries used by the data-quality guard, features and explanations."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date

from poshan.growth.zscores import DAYS_PER_MONTH, expected_weight_gain

FLAT_TOLERANCE_KG = 0.1


@dataclass(frozen=True)
class Point:
    on: date
    weight_kg: float | None
    whz: float | None = None
    waz: float | None = None


def slope_per_30d(points: Sequence[tuple[date, float]]) -> float | None:
    """Least-squares slope of a value per 30 days; None with fewer than 2 points."""
    if len(points) < 2:
        return None
    t0 = points[0][0]
    xs = [(d - t0).days / 30.0 for d, _ in points]
    ys = [v for _, v in points]
    n = len(xs)
    mx, my = sum(xs) / n, sum(ys) / n
    sxx = sum((x - mx) ** 2 for x in xs)
    if sxx == 0:
        return None
    sxy = sum((x - mx) * (y - my) for x, y in zip(xs, ys, strict=True))
    return sxy / sxx


def flat_weight_span(points: Sequence[Point]) -> tuple[float, float | None]:
    """Months over which weight has stayed within +/-0.1 kg of the latest weight.

    Returns (months, weight). Measured from the earliest point of the trailing flat run to the latest
    point, so a child weighed at 8.0 kg in Aug, Sep, Oct and Nov has been flat for ~3 months.
    """
    pts = [p for p in points if p.weight_kg is not None]
    if len(pts) < 2:
        return 0.0, (pts[-1].weight_kg if pts else None)
    latest = pts[-1]
    assert latest.weight_kg is not None
    start = latest
    for p in reversed(pts[:-1]):
        assert p.weight_kg is not None
        if abs(p.weight_kg - latest.weight_kg) <= FLAT_TOLERANCE_KG + 1e-9:
            start = p
        else:
            break
    months = (latest.on - start.on).days / DAYS_PER_MONTH
    return round(months, 2), latest.weight_kg


def velocity_ratio(sex: str, dob: date, points: Sequence[Point], window_days: int = 100) -> float | None:
    """Observed weight gain over the window divided by the WHO-expected gain at the child's own WAZ."""
    pts = [p for p in points if p.weight_kg is not None and p.waz is not None]
    if len(pts) < 2:
        return None
    last = pts[-1]
    first = next((p for p in pts if (last.on - p.on).days <= window_days), None)
    if first is None or first is last or (last.on - first.on).days < 25:
        return None
    assert first.weight_kg is not None and last.weight_kg is not None and first.waz is not None
    exp = expected_weight_gain(sex, (first.on - dob).days, (last.on - dob).days, first.waz)
    if exp is None or exp <= 0.05:
        return None
    ratio = (last.weight_kg - first.weight_kg) / exp
    return max(-3.0, min(3.0, ratio))
