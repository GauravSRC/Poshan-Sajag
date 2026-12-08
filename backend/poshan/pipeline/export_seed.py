"""Export the runtime seed bundle -> artifacts/seed/block.json.gz (pipeline-only).

The API seeds its database from this one gzipped JSON file with the standard library only (no pandas
or pyarrow at runtime). It holds the linked Child-360 records with screened measurements and stored
z-scores, recent meal attendance, centre metadata, centre data-quality scores and linkage review cards.
Identity fields are plain here (all synthetic); the API encrypts them at rest.
"""

from __future__ import annotations

import gzip
import hashlib
import json
import math
from datetime import date, timedelta
from typing import Any

from poshan.core.config import get_settings
from poshan.features.child_data import ChildData
from poshan.linkage.review import build_cards

HCM_DAYS = 120


def _iso(d: date | None) -> str | None:
    return None if d is None else d.isoformat()


def _r(v: float | None, n: int = 3) -> float | None:
    return None if v is None else round(float(v), n)


def _clean(v: Any) -> Any:
    """NaN/inf -> None so the bundle is strict JSON."""
    if isinstance(v, float) and not math.isfinite(v):
        return None
    if isinstance(v, dict):
        return {k: _clean(x) for k, x in v.items()}
    if isinstance(v, list):
        return [_clean(x) for x in v]
    return v


def child_record(cd: ChildData, profile: dict[str, Any], today: date) -> dict[str, Any]:
    start = today - timedelta(days=HCM_DAYS)
    hcm = [(d, p) for d, p in zip(cd.hcm_dates, cd.hcm_present, strict=True) if d >= start]
    return {
        "id": cd.child_id, "awc": cd.awc, "sex": cd.sex, "dob": cd.dob.isoformat(),
        "identity": {k: profile.get(k) for k in ("given_latin", "given_deva", "mother", "father", "father_deva",
                                                  "surname", "phone_hash")},
        "audit_social_group": profile.get("audit_social_group"),
        "lbw": cd.lbw, "birth_weight": cd.birth_weight,
        "household": cd.household, "sources": cd.sources,
        "measurements": [{
            "mid": m.mid, "on": m.on.isoformat(), "w": m.weight_kg, "h": m.height_cm, "muac": m.muac_mm,
            "oedema": m.oedema, "status": m.status, "codes": m.dq_codes, "sup": _iso(m.superseded_on),
            "z": None if m.z is None else {"ad": m.z.age_days, "am": _r(m.z.age_months, 4), "waz": _r(m.z.waz),
                                            "haz": _r(m.z.haz), "whz": _r(m.z.whz), "muacz": _r(m.z.muacz),
                                            "flags": {k: v for k, v in m.z.flags.items() if v}},
        } for m in cd.measurements],
        "thr": [[d.isoformat(), got] for d, got in cd.thr],
        "illness": [[d.isoformat(), k] for d, k in cd.illness],
        "vaccines": [[d.isoformat(), _iso(g)] for d, g in cd.vaccines],
        "hcm": {"dates": [d.isoformat() for d, _ in hcm], "present": "".join("1" if p else "0" for _, p in hcm)},
        "events": cd.events,
    }


def run() -> dict[str, Any]:
    from poshan.risk.dataset import load_or_build

    s = get_settings()
    _, kids, profiles = load_or_build()
    art = s.artifacts_dir
    awcs = json.loads((art / "data" / "awcs.json").read_text(encoding="utf-8"))
    dq = json.loads((art / "evidence" / "dq.json").read_text(encoding="utf-8"))
    pairs = json.loads((art / "linkage" / "review_pairs.json").read_text(encoding="utf-8"))
    bundle = {
        "synthetic": True,
        "demo_today": s.demo_today.isoformat(),
        "awcs": awcs,
        "dq_centres": dq.get("centres", {}),
        "children": [child_record(cd, profiles.get(cd.child_id, {}), s.demo_today)
                     for cd in sorted(kids, key=lambda c: c.child_id)],
        "review_cards": [c.as_dict() for c in build_cards(pairs)],
    }
    raw = json.dumps(_clean(bundle), allow_nan=False, ensure_ascii=False, separators=(",", ":"), sort_keys=True).encode("utf-8")
    bundle_hash = hashlib.sha256(raw).hexdigest()[:16]
    out = art / "seed"
    out.mkdir(exist_ok=True)
    # mtime=0 keeps the gzip bytes identical across rebuilds
    with gzip.GzipFile(out / "block.json.gz", "wb", compresslevel=9, mtime=0) as f:
        f.write(raw)
    (out / "version.json").write_text(json.dumps({"hash": bundle_hash, "children": len(bundle["children"])}),
                                      encoding="utf-8", newline="\n")
    print(f"seed bundle: {len(bundle['children'])} children, {len(raw) / 1e6:.1f} MB raw, "
          f"{(out / 'block.json.gz').stat().st_size / 1e6:.2f} MB gz, hash {bundle_hash}")
    return {"hash": bundle_hash}


def main() -> None:
    run()


if __name__ == "__main__":
    main()
