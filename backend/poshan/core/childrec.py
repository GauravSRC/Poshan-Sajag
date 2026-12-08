"""Convert stored child records (seed bundle or database rows) into the shared ChildData structure.

The seed bundle and the `children` / `measurements` tables use the same compact JSON shapes, so one
converter serves both. Z-scores are stored with each reading and are not recomputed on load.
"""

from __future__ import annotations

from datetime import date
from typing import Any

from poshan.features.child_data import ChildData, Measurement
from poshan.growth.zscores import ZScores


def d(v: str | None) -> date | None:
    return None if v is None else date.fromisoformat(v)


def z_from(rec: dict[str, Any] | None) -> ZScores | None:
    if rec is None:
        return None
    return ZScores(rec.get("ad"), rec.get("am"), rec.get("waz"), rec.get("haz"), rec.get("whz"), rec.get("muacz"),
                   {k: bool(v) for k, v in (rec.get("flags") or {}).items()})


def z_to(z: ZScores | None) -> dict[str, Any] | None:
    if z is None:
        return None

    def r(v: float | None, n: int = 3) -> float | None:
        return None if v is None else round(float(v), n)

    return {"ad": z.age_days, "am": r(z.age_months, 4), "waz": r(z.waz), "haz": r(z.haz), "whz": r(z.whz),
            "muacz": r(z.muacz), "flags": {k: v for k, v in z.flags.items() if v}}


def measurement(m: dict[str, Any]) -> Measurement:
    return Measurement(
        mid=m["mid"], on=date.fromisoformat(m["on"]), weight_kg=m.get("w"), height_cm=m.get("h"),
        muac_mm=m.get("muac"), oedema=bool(m.get("oedema")), status=m.get("status", "ok"),
        superseded_on=d(m.get("sup")), dq_codes=list(m.get("codes") or []), confirmed=bool(m.get("confirmed")),
        z=z_from(m.get("z")),
    )


def child_data(rec: dict[str, Any], measurements: list[dict[str, Any]] | None = None) -> ChildData:
    """`rec` uses the seed-bundle keys; `measurements` overrides rec["measurements"] when given."""
    cd = ChildData(rec["id"], rec["awc"], rec["sex"], date.fromisoformat(rec["dob"]), lbw=rec.get("lbw"),
                   birth_weight=rec.get("birth_weight"))
    cd.measurements = [measurement(m) for m in (measurements if measurements is not None else rec["measurements"])]
    cd.thr = [(date.fromisoformat(a), bool(b)) for a, b in rec.get("thr") or []]
    cd.illness = [(date.fromisoformat(a), str(b)) for a, b in rec.get("illness") or []]
    cd.vaccines = [(date.fromisoformat(a), d(b)) for a, b in rec.get("vaccines") or []]
    hcm = rec.get("hcm") or {}
    cd.hcm_dates = [date.fromisoformat(x) for x in hcm.get("dates", [])]
    cd.hcm_present = [c == "1" for c in hcm.get("present", "")]
    cd.household = dict(rec.get("household") or {})
    cd.events = list(rec.get("events") or [])
    cd.sources = dict(rec.get("sources") or {})
    cd.sort()
    return cd
