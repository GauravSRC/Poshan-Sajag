"""Assemble Child-360 records from the linked multi-source exports (pipeline-only; uses pandas).

Golden child IDs come from the linkage clusters. Every transactional row is attached through the
source record that logged it, so a record the linker missed simply leaves that signal missing.
"""

from __future__ import annotations

import json
from collections import defaultdict
from datetime import date
from pathlib import Path
from typing import Any

import pandas as pd

from poshan.dq.guard import Reading
from poshan.dq.history import screen
from poshan.features.child_data import ChildData, Measurement


def _d(v: Any) -> date | None:
    if v is None or (isinstance(v, float) and pd.isna(v)) or v is pd.NaT:
        return None
    if isinstance(v, pd.Timestamp):
        return None if pd.isna(v) else v.date()
    if isinstance(v, date):
        return v
    return date.fromisoformat(str(v)[:10])


def _f(v: Any) -> float | None:
    return None if v is None or pd.isna(v) else float(v)


def screen_child(cd: ChildData, today: date) -> None:
    """Run the DQ guard over the full history; mark status, codes and supersession."""
    cd.sort()
    readings = [Reading(m.on, m.weight_kg, m.height_cm, m.muac_mm, m.oedema) for m in cd.measurements]
    out = screen(cd.sex, cd.dob, readings, today, refs=list(range(len(cd.measurements))))
    order = [s.ref for s in out]
    for pos, s in enumerate(out):
        m = cd.measurements[int(str(s.ref))]
        m.status = s.result.status
        m.dq_codes = s.result.codes
        m.z = s.result.z
        if s.superseded and pos + 1 < len(out):
            m.superseded_on = cd.measurements[int(str(order[pos + 1]))].on


def assemble(data_dir: Path, linkage_dir: Path, today: date) -> tuple[list[ChildData], dict[str, dict[str, Any]]]:
    src_to_child: dict[str, str | None] = json.loads((linkage_dir / "clusters.json").read_text(encoding="utf-8"))["src_to_child"]
    src = pd.read_parquet(data_dir / "source_records.parquet")
    by_child: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for r in src.drop(columns=["truth_child_id"]).to_dict("records"):
        cid = src_to_child.get(r["src_id"])
        if cid:
            by_child[cid].append(r)

    fam_hh = pd.read_parquet(data_dir / "family_households.parquet").set_index("fid_hh_id")
    fam_mem = pd.read_parquet(data_dir / "family_members.parquet")
    member_hh = dict(zip(fam_mem["fid_member_id"], fam_mem["fid_hh_id"], strict=True))
    sam_hist = pd.read_parquet(data_dir / "ekavach_sam_history.parquet")
    hh_sam: dict[str, dict[str, Any]] = {}
    for r in sam_hist.to_dict("records"):
        hh = member_hh.get(r["fid_member_id"])
        if hh:
            hh_sam[hh] = r

    children: dict[str, ChildData] = {}
    profiles: dict[str, dict[str, Any]] = {}
    for cid, recs in sorted(by_child.items()):
        pts = sorted((r for r in recs if r["source"] == "pt"), key=lambda r: r["src_id"])
        if not pts:
            continue
        pt = pts[0]
        sources: dict[str, list[str]] = defaultdict(list)
        for r in recs:
            sources[r["source"]].append(r["src_id"])
        ekv = next((r for r in recs if r["source"] == "ekavach"), None)
        fid = next((r for r in recs if r["source"] == "family_id"), None)
        household: dict[str, Any] = {}
        social_group = None
        if fid is not None and fid["src_id"] in member_hh:
            hh_id = member_hh[fid["src_id"]]
            h = fam_hh.loc[hh_id]
            household = {"fid_hh_id": hh_id, "size": int(h["size"]), "migration": bool(h["migration_flag"]),
                         "sibling_sam": hh_id in hh_sam}
            if hh_id in hh_sam:
                s = hh_sam[hh_id]
                household.update({"sibling_sam_year": int(s["treated_year"]), "sibling_relation_hi": s["relation_hi"],
                                  "sibling_relation_en": s["relation_en"]})
            social_group = h["audit_social_group"]
        dob = _d(pt["dob_raw"])
        assert dob is not None
        children[cid] = ChildData(child_id=cid, awc=f"AWC-{cid.split('-')[1]}", sex=str(pt["sex_raw"]), dob=dob,
                                  household=household, sources=dict(sources))
        profiles[cid] = {
            "given_latin": str(pt["given_raw"]).strip(),
            "given_deva": ekv["given_raw"] if ekv is not None else None,
            "mother": str(pt["mother_raw"]).split()[0] if pt["mother_raw"] else None,
            "father": (str(fid["father_raw"]).split()[0] if fid is not None and fid["father_raw"] else None),
            "father_deva": ekv["father_raw"] if ekv is not None else None,
            "surname": (str(fid["father_raw"]).split()[-1] if fid is not None and fid["father_raw"]
                        and len(str(fid["father_raw"]).split()) > 1 else None),
            "phone_hash": pt["phone_hash"],
            "audit_social_group": social_group,
        }

    cd: ChildData | None

    def owner(sid: str) -> ChildData | None:
        cid = src_to_child.get(sid)
        return children.get(cid) if cid else None

    meas = pd.read_parquet(data_dir / "measurements.parquet")
    for i, r in enumerate(meas.to_dict("records")):
        cd = owner(r["src_id"])
        if cd is None:
            continue
        on = _d(r["date"])
        assert on is not None
        cd.measurements.append(Measurement(
            mid=f"M{i:06d}", on=on, weight_kg=_f(r["weight_kg"]), height_cm=_f(r["height_cm"]),
            muac_mm=_f(r["muac_mm"]), oedema=bool(r["oedema"]), confirmed=True))
    for r in pd.read_parquet(data_dir / "thr.parquet").to_dict("records"):
        cd = owner(r["src_id"])
        if cd is not None:
            cd.thr.append((_d(r["cycle_date"]), bool(r["collected"])))  # type: ignore[arg-type]
    hcm = pd.read_parquet(data_dir / "hcm.parquet")
    for sid, g in hcm.groupby("src_id"):
        cd = owner(str(sid))
        if cd is not None:
            cd.hcm_dates = [d.date() for d in pd.to_datetime(g["date"])]
            cd.hcm_present = [bool(x) for x in g["present"]]
    for r in pd.read_parquet(data_dir / "ekavach_illness.parquet").to_dict("records"):
        cd = owner(r["src_id"])
        if cd is not None:
            cd.illness.append((_d(r["report_date"]), str(r["illness"])))  # type: ignore[arg-type]
    for r in pd.read_parquet(data_dir / "ekavach_birth.parquet").to_dict("records"):
        cd = owner(r["src_id"])
        if cd is not None:
            cd.birth_weight = float(r["birth_weight_kg"])
            cd.lbw = cd.birth_weight < 2.5
    for r in pd.read_parquet(data_dir / "uwin_vaccines.parquet").to_dict("records"):
        cd = owner(r["src_id"])
        if cd is not None:
            cd.vaccines.append((_d(r["due_date"]), _d(r["given_date"])))  # type: ignore[arg-type]
    events = pd.read_parquet(data_dir / "app_events.parquet")
    for r in events.to_dict("records"):
        cd = owner(r["pt_src_id"])
        if cd is not None:
            ev = {k: (v.isoformat() if isinstance(v, date) else v) for k, v in r.items()
                  if k not in ("truth_child_id", "pt_src_id") and not (isinstance(v, float) and pd.isna(v))}
            cd.events.append(ev)
    for cd in children.values():
        screen_child(cd, today)
    return list(children.values()), profiles
