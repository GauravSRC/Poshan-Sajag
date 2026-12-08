"""Export what the offline app needs to run the growth checks on the device (pipeline stage `export_js`).

Writes to frontend/src/lib/growth/:
- dq_messages.json: the worker-facing data-quality messages (same text as the API)
- fixtures.json: z-scores, data-quality outcomes and safety tiers computed here in Python, which the
  TypeScript implementation must reproduce (parity test in growth.test.ts)
"""

from __future__ import annotations

import json
import random
from datetime import date, timedelta
from typing import Any

from poshan.core.config import BACKEND_DIR
from poshan.dq import guard
from poshan.growth.zscores import zscores
from poshan.risk import rules

OUT = BACKEND_DIR.parent / "frontend" / "src" / "lib" / "growth"
SEED = 2026
TODAY = date(2026, 12, 8)


def _z_cases(rng: random.Random) -> list[dict[str, Any]]:
    out = []
    for i in range(160):
        sex = rng.choice("MF")
        days = rng.randint(0, 1826) if i % 8 else rng.choice([0, 30, 182, 730, 731, 1825, 1826])
        dob = TODAY - timedelta(days=days)
        months = days / 30.4375
        h = round(49 + 1.6 * months ** 0.85 + rng.gauss(0, 4), 1) if rng.random() < 0.85 else None
        w = round(3.3 + 0.32 * months ** 0.95 + rng.gauss(0, 1.3 if i % 10 else 3.0), 1)
        w = max(1.2, w)
        muac = round(rng.uniform(95, 165)) if months >= 3 and rng.random() < 0.5 else None
        z = zscores(sex, dob, TODAY, weight_kg=w, height_cm=h, muac_mm=muac)
        out.append({"sex": sex, "dob": dob.isoformat(), "on": TODAY.isoformat(), "weight_kg": w, "height_cm": h,
                    "muac_mm": muac, "waz": z.waz, "haz": z.haz, "whz": z.whz, "muacz": z.muacz, "flags": z.flags})
    return out


def _dq_case(sex: str, dob: date, reading: guard.Reading, history: list[guard.PriorReading]) -> dict[str, Any]:
    r = guard.check(sex, dob, reading, history, TODAY)
    return {
        "sex": sex, "dob": dob.isoformat(),
        "reading": {"on": reading.on.isoformat(), "weight_kg": reading.weight_kg, "height_cm": reading.height_cm,
                    "muac_mm": reading.muac_mm, "oedema": reading.oedema},
        "history": [{"on": h.on.isoformat(), "weight_kg": h.weight_kg, "height_cm": h.height_cm} for h in history],
        "status": r.status, "codes": r.codes, "would_be_sam": r.would_be_sam, "confirm_today": r.confirm_today,
        "suggested": r.suggested, "messages_hi": [i.message("hi") for i in r.issues],
    }


def _dq_cases(rng: random.Random) -> list[dict[str, Any]]:
    P = guard.PriorReading
    R = guard.Reading
    kabir_dob = TODAY - timedelta(days=282)
    cases = [
        _dq_case("M", kabir_dob, R(TODAY, 7.2), [P(TODAY - timedelta(days=30), 8.4, 70.0)]),   # Kabir: drop
        _dq_case("M", kabir_dob, R(TODAY, 8.5), [P(TODAY - timedelta(days=30), 8.4, 70.0)]),   # Kabir corrected
        _dq_case("M", kabir_dob, R(TODAY, 72.0), [P(TODAY - timedelta(days=30), 8.4, 70.0)]),  # unit slip
        _dq_case("F", TODAY - timedelta(days=500), R(TODAY, 0.82), []),                         # unit slip x10
        _dq_case("F", TODAY - timedelta(days=500), R(TODAY, 9.0, 0.78), []),                    # height in metres
        _dq_case("F", TODAY - timedelta(days=60), R(TODAY, 5.3), [P(TODAY - timedelta(days=30), 4.4, None)]),  # infant gain
        _dq_case("M", TODAY - timedelta(days=400), R(TODAY, 11.9), [P(TODAY - timedelta(days=28), 9.6, 75.0)]),  # jump
        _dq_case("M", TODAY - timedelta(days=400), R(TODAY, 9.5, 72.0), [P(TODAY - timedelta(days=28), 9.6, 75.0)]),  # length
        _dq_case("F", TODAY - timedelta(days=700), R(TODAY + timedelta(days=2), 9.5), []),     # future date
        _dq_case("F", TODAY + timedelta(days=5), R(TODAY, 3.5), []),                            # before dob
        _dq_case("M", TODAY - timedelta(days=2300), R(TODAY, 17.0), []),                        # older than 72 m
        _dq_case("F", TODAY - timedelta(days=731), R(TODAY, 7.7, 79.7, 112.0), []),             # SAM face value
        _dq_case("F", TODAY - timedelta(days=731), R(TODAY, 6.2, 79.7, 112.0),
                 [P(TODAY - timedelta(days=30), 7.6, 79.5)]),                                    # SAM + drop: confirm today
        _dq_case("M", TODAY - timedelta(days=900), R(TODAY, 4.0, 86.0), []),                    # implausible WHZ
        _dq_case("F", TODAY - timedelta(days=300), R(TODAY, 8.0, 105.0), []),                   # implausible HAZ
        _dq_case("M", TODAY - timedelta(days=400), R(TODAY, 9.6, None, None, True), []),        # oedema
        _dq_case("M", TODAY - timedelta(days=400), R(TODAY, 8.0), [P(TODAY - timedelta(days=60), 9.6, 75.0)]),  # gap > 35 d
    ]
    for _ in range(60):
        sex = rng.choice("MF")
        days = rng.randint(40, 1900)
        dob = TODAY - timedelta(days=days)
        months = days / 30.4375
        base = 3.3 + 0.32 * months ** 0.95
        prev_gap = rng.choice([14, 28, 30, 33, 40])
        prev_w = round(base + rng.gauss(0, 0.8), 1)
        prev_h = round(49 + 1.6 * months ** 0.85, 1) if rng.random() < 0.7 else None
        hist = [P(TODAY - timedelta(days=prev_gap), prev_w, prev_h)]
        w = round(prev_w * (1 + rng.gauss(0, 0.09)), 1)
        h = round((prev_h or 49 + 1.6 * months ** 0.85) + rng.gauss(0.3, 1.2), 1) if rng.random() < 0.6 else None
        muac = round(rng.uniform(100, 160)) if rng.random() < 0.3 else None
        cases.append(_dq_case(sex, dob, R(TODAY, max(1.0, w), h, muac), hist))
    return cases


def _safety_cases(rng: random.Random) -> list[dict[str, Any]]:
    out = []
    for _ in range(120):
        age = round(rng.uniform(0, 75), 2)
        whz = round(rng.uniform(-4.5, 1.5), 2) if rng.random() < 0.9 else None
        waz = round(rng.uniform(-4.5, 1.5), 2) if rng.random() < 0.9 else None
        muac = round(rng.uniform(100, 150)) if rng.random() < 0.5 else None
        oedema = rng.random() < 0.05
        r = rules.classify(age, whz, waz, muac, oedema)
        out.append({"age_months": age, "whz": whz, "waz": waz, "muac_mm": muac, "oedema": oedema,
                    "status": r.status, "tier": r.tier, "codes": r.codes})
    return out


def run() -> dict[str, int]:
    rng = random.Random(SEED)
    OUT.mkdir(parents=True, exist_ok=True)
    msgs = {k: {"hi": v["hi"], "en": v["en"], "severity": v["severity"]} for k, v in guard.messages().items()}
    (OUT / "dq_messages.json").write_text(json.dumps(msgs, ensure_ascii=False, indent=1), encoding="utf-8",
                                          newline="\n")
    fx = {"today": TODAY.isoformat(), "z": _z_cases(rng), "dq": _dq_cases(rng), "safety": _safety_cases(rng)}
    (OUT / "fixtures.json").write_text(json.dumps(fx, ensure_ascii=False, separators=(",", ":")), encoding="utf-8",
                                       newline="\n")
    counts = {k: len(v) for k, v in fx.items() if isinstance(v, list)}
    print("growth fixtures:", counts)
    return counts


if __name__ == "__main__":
    run()
