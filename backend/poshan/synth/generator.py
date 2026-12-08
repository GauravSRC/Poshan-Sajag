"""Synthetic block generator (seeded, deterministic).

Produces 12+ months of messy, multi-source records for a fictional block of 20 Anganwadi centres:
Poshan Tracker growth monitoring, FRS take-home-ration and hot-cooked-meal logs, eKavach illness and
birth records, U-WIN immunisation and UP Family ID households. Children follow a latent WHZ process
(mean-reverting AR(1) + seasonal illness shocks + missed-ration drift + household vulnerability).

Columns prefixed `truth_` are hidden ground truth kept only for evaluation (linkage accuracy, DQ-guard
recall). Nothing downstream may use them as inputs.

Run: python -m poshan.synth.generator
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import yaml

from poshan.core.config import get_settings
from poshan.growth.zscores import (
    DAYS_PER_MONTH,
    nutrition_status,
    stature_for_haz,
    value_at_z,
    weight_for_whz,
    zscores,
)
from poshan.synth import messy_sources as ms
from poshan.synth.hero_cases import HERO_AWC, Hero, heroes

CONFIG_PATH = Path(__file__).with_name("config.yaml")
WEEK = timedelta(days=7)
VACCINES = [("BCG", 0), ("OPV-0", 0), ("HepB-0", 0), ("Penta-1", 42), ("Penta-2", 70), ("Penta-3", 98),
            ("MR-1", 270), ("MR-2", 480), ("DPT-B1", 480)]
HOLIDAYS = {(1, 26), (8, 15), (10, 2), (11, 9), (3, 4)}


def load_config() -> dict[str, Any]:
    cfg: dict[str, Any] = yaml.safe_load(CONFIG_PATH.read_text(encoding="utf-8"))
    return cfg


def _monday(d: date) -> date:
    return d - timedelta(days=d.weekday())


def _shift_sunday(d: date) -> date:
    return d + timedelta(days=1) if d.weekday() == 6 else d


def _month_iter(start: date, end: date) -> list[tuple[int, int]]:
    out, y, m = [], start.year, start.month
    while (y, m) <= (end.year, end.month):
        out.append((y, m))
        m += 1
        if m == 13:
            y, m = y + 1, 1
    return out


def _is_workday(d: date) -> bool:
    return d.weekday() != 6 and (d.month, d.day) not in HOLIDAYS


@dataclass
class Household:
    hh_id: str
    awc: int
    size: int
    food_insecure: bool
    migration: bool
    sibling_sam: bool
    sibling_sam_year: int | None
    sibling_relation_hi: str | None
    sibling_relation_en: str | None
    sibling_name: ms.Name | None
    social_group: str
    mother: ms.Name
    father: ms.Name
    surname: ms.Name
    phone: str
    migration_weeks: list[tuple[date, date]] = field(default_factory=list)


@dataclass
class Child:
    cid: str
    hh: Household
    awc: int
    sex: str
    dob: date
    given: ms.Name
    haz: float
    mu: float
    lbw: bool
    birth_weight: float
    hero: Hero | None = None
    # latent weekly series
    weeks: list[date] = field(default_factory=list)
    whz: list[float] = field(default_factory=list)
    hazs: list[float] = field(default_factory=list)
    ill_weeks: set[date] = field(default_factory=set)


class Generator:
    def __init__(self, cfg: dict[str, Any], demo_today: date) -> None:
        self.cfg = cfg
        self.rng = np.random.default_rng(int(cfg["seed"]))
        self.T = demo_today
        rs = cfg["record_start"]
        self.rec_start = rs if isinstance(rs, date) else date.fromisoformat(str(rs))
        self.sim_start = _monday(self.rec_start) - WEEK * int(cfg["sim_warmup_weeks"])
        n_weeks = (self.T - self.sim_start).days // 7 + 1
        self.week_dates = [self.sim_start + WEEK * k for k in range(n_weeks)]
        self.awcs: list[dict[str, Any]] = []
        self.households: list[Household] = []
        self.children: list[Child] = []
        self.rows: dict[str, list[dict[str, Any]]] = {k: [] for k in (
            "measurements", "thr", "hcm", "illness_truth", "ekavach_illness", "ekavach_birth", "ekavach_sam_history",
            "uwin_vaccines", "family_households", "family_members", "source_records", "app_events")}
        self._ids: dict[str, int] = {}

    # ------------------------------------------------------------------ ids
    def _next(self, prefix: str, width: int = 6) -> str:
        self._ids[prefix] = self._ids.get(prefix, 0) + 1
        return f"{prefix}-{self._ids[prefix]:0{width}d}"

    # ------------------------------------------------------------------ geography
    def build_awcs(self) -> None:
        b = self.cfg["block"]
        sector_of = {n: s["id"] for s in self.cfg["sectors"] for n in s["awcs"]}
        for i, (vl, vh) in enumerate(self.cfg["villages"], start=1):
            ang = self.rng.uniform(0, 2 * math.pi)
            rad = b["jitter_deg"] * math.sqrt(self.rng.uniform(0.05, 1))
            gm_day = 8 if i == HERO_AWC else 3 + (i * 7) % 20
            self.awcs.append({
                "awc": f"AWC-{i:02d}", "num": i, "sector": sector_of[i], "village": vl, "village_hi": vh,
                "lat": round(b["centre_lat"] + rad * math.sin(ang), 5),
                "lon": round(b["centre_lon"] + rad * math.cos(ang), 5),
                "gm_day": gm_day, "thr_day": 2, "capacity": 5,
            })

    def gm_date(self, awc: int, y: int, m: int) -> date:
        return _shift_sunday(date(y, m, self.awcs[awc - 1]["gm_day"]))

    def thr_date(self, y: int, m: int) -> date:
        return _shift_sunday(date(y, m, 2))

    # ------------------------------------------------------------------ population
    def _household(self, awc: int, spec: dict[str, Any] | None = None, hero: Hero | None = None) -> Household:
        p = self.cfg["population"]
        rng = self.rng
        groups = list(p["social_groups"].keys())
        group = spec["social_group"] if spec else str(rng.choice(groups, p=list(p["social_groups"].values())))
        fi = spec["food_insecure"] if spec else bool(
            rng.random() < p["food_insecure"] + p["social_group_food_insecure_uplift"][group])
        mig = spec["migration"] if spec else bool(rng.random() < p["migration"])
        sib = spec["sibling_sam"] if spec else bool(rng.random() < p["sibling_sam_history"] * (1.6 if fi else 0.8))
        sib_year = spec.get("sibling_sam_year") if spec else (int(rng.integers(2022, 2026)) if sib else None)
        if spec and spec.get("sibling_sam"):
            rel_hi, rel_en = spec["sibling_relation_hi"], spec["sibling_relation_en"]
            sib_name = ms.Name(*spec["sibling_name"])
        elif sib:
            girl = rng.random() < 0.5
            rel_hi, rel_en = ("बड़ी बहन", "elder sister") if girl else ("बड़ा भाई", "elder brother")
            sib_name = ms.pick(rng, ms.GIRLS if girl else ms.BOYS)
        else:
            rel_hi = rel_en = None
            sib_name = None
        hh = Household(
            hh_id=self._next("HH", 5), awc=awc,
            size=int(spec["size"]) if spec else int(rng.integers(p["household_size"][0], p["household_size"][1] + 1)),
            food_insecure=fi, migration=mig, sibling_sam=sib, sibling_sam_year=sib_year,
            sibling_relation_hi=rel_hi, sibling_relation_en=rel_en, sibling_name=sib_name, social_group=group,
            mother=ms.Name(*hero.mother) if hero else ms.pick(rng, ms.MOTHERS),
            father=ms.Name(*hero.father) if hero else ms.pick(rng, ms.FATHERS),
            surname=ms.Name(*hero.surname) if hero else ms.pick(rng, ms.SURNAMES),
            phone=ms.phone_number(rng),
        )
        if mig:
            for yr in (2025, 2026):
                start = date(yr, int(rng.choice([2, 3, 10])), int(rng.integers(1, 25)))
                hh.migration_weeks.append((start, start + timedelta(weeks=int(rng.integers(5, 10)))))
        self.households.append(hh)
        return hh

    def _child(self, hh: Household, dob: date, sex: str | None = None, hero: Hero | None = None) -> Child:
        p, g = self.cfg["population"], self.cfg["growth"]
        rng = self.rng
        sex = sex or ("F" if rng.random() < p["share_female"] else "M")
        lbw = bool(rng.random() < p["lbw"] + (0.08 if hh.food_insecure else 0.0))
        bw = float(rng.uniform(1.8, 2.45)) if lbw else float(np.clip(rng.normal(2.95, 0.3), 2.5, 4.2))
        mu = (g["whz_base"] + rng.normal(0, g["whz_child_sd"]) + g["whz_food_insecure"] * hh.food_insecure
              + g["whz_lbw"] * lbw + g["whz_sibling_sam"] * hh.sibling_sam + g["whz_migration"] * hh.migration)
        if hero is not None:
            given = ms.Name(*hero.given)
            haz = hero.haz
            lbw, bw = False, 2.8
        else:
            taken = {k.given.latin for k in self.children if k.hh is hh}
            given = ms.pick(rng, ms.GIRLS if sex == "F" else ms.BOYS)
            while given.latin in taken:  # siblings never share a given name
                given = ms.pick(rng, ms.GIRLS if sex == "F" else ms.BOYS)
            haz = float(rng.normal(g["haz_mean"], g["haz_sd"]))
        c = Child(cid=self._next("T", 5), hh=hh, awc=hh.awc, sex=sex, dob=dob, given=given, haz=haz, mu=float(mu),
                  lbw=lbw, birth_weight=round(bw, 2), hero=hero)
        self.children.append(c)
        return c

    def build_population(self) -> None:
        p = self.cfg["population"]
        rng = self.rng
        span_months = p["max_age_months"] + len(_month_iter(self.rec_start, self.T))
        per_awc_total = round(p["children_active_per_awc"] * span_months / p["max_age_months"])
        earliest = self.T - timedelta(days=int(span_months * DAYS_PER_MONTH))
        hero_list = heroes(self.T)
        for a in self.awcs:
            n = a["num"]
            created = 0
            for h in (h for h in hero_list if h.awc == n):
                hh = self._household(n, h.household, hero=h)
                self._child(hh, h.dob, h.sex, hero=h)
                created += 1
            while created < per_awc_total:
                k = int(rng.choice([1, 2, 3], p=p["kids_per_household_weights"]))
                hh = self._household(n)
                dob = earliest + timedelta(days=int(rng.integers(0, (self.T - earliest).days - 10)))
                for _ in range(k):
                    if dob > self.T - timedelta(days=10) or created >= per_awc_total:
                        break
                    self._child(hh, dob)
                    created += 1
                    dob = dob + timedelta(days=int(rng.integers(20, 40) * DAYS_PER_MONTH))

    # ------------------------------------------------------------------ latent process
    def _age_effect(self, age_m: float) -> float:
        e = self.cfg["growth"]["age_effect"]
        if age_m < 6:
            return float(e["lt6"])
        if age_m < 24:
            return float(e["m6_24"])
        if age_m < 36:
            return float(e["m24_36"])
        return float(e["m36_plus"])

    def _illness_age_mult(self, age_m: float) -> float:
        e = self.cfg["growth"]["illness_age_mult"]
        if age_m < 6:
            return float(e["lt6"])
        if age_m < 24:
            return float(e["m6_24"])
        if age_m < 60:
            return float(e["m24_60"])
        return float(e["m60_plus"])

    def _away(self, hh: Household, d: date) -> bool:
        return any(s <= d <= e for s, e in hh.migration_weeks)

    def simulate(self) -> None:
        g = self.cfg["growth"]
        rng = self.rng
        thr_cycles = {(y, m): self.thr_date(y, m) for y, m in _month_iter(self.sim_start, self.T)}
        for c in self.children:
            x = float(rng.normal(0, g["ar_sigma"] / math.sqrt(1 - g["ar_phi"] ** 2)))
            s = 0.0
            hz = c.haz
            drift_left = 0
            ill_left, ill_rate = 0, 0.0
            missed_last = False
            hero = c.hero
            hero_ill = {date.fromisoformat(d): (t, rep) for d, t, rep in hero.illness} if hero else {}
            curated_infant = c.awc == HERO_AWC and hero is None and (self.T - c.dob).days <= 300
            for w in self.week_dates:
                age_d = (w - c.dob).days
                if age_d < 0:
                    continue
                age_m = age_d / DAYS_PER_MONTH
                if age_m > 73:
                    break
                s *= g["shock_decay"]
                # illness
                if hero is None:
                    haz_w = g["illness_weekly_hazard"] * g["illness_season"].get(w.month, 1.0) * \
                        (g["illness_food_insecure_mult"] if c.hh.food_insecure else 1.0) * self._illness_age_mult(age_m)
                    if rng.random() < haz_w:
                        onset = w + timedelta(days=int(rng.integers(0, 7)))
                        drop = float(rng.uniform(*g["illness_drop"]))
                        kind = "diarrhoea" if rng.random() < 0.6 else "ari"
                        # weight loss accumulates over the weeks after onset (synthetic assumption)
                        ill_rate += drop / g["illness_onset_weeks"]
                        ill_left = int(g["illness_onset_weeks"])
                        self._record_illness(c, onset, kind, drop, reported=None)
                        c.ill_weeks.add(w)
                else:
                    for onset, (kind, rep) in hero_ill.items():
                        if w <= onset < w + WEEK:
                            self._record_illness(c, onset, kind, 0.5, reported=rep)
                            c.ill_weeks.add(w)
                # THR (6-36 months)
                for (y, m), td in thr_cycles.items():
                    if w <= td < w + WEEK and 183 <= (td - c.dob).days <= 1096 and td >= self.rec_start - WEEK:
                        if hero is not None:
                            missed = f"{y}-{m:02d}" in hero.thr_missed_cycles
                        elif self._away(c.hh, td):
                            missed = True
                        else:
                            pm = g["thr_miss_after_miss"] if missed_last else (
                                g["thr_miss_base"] + g["thr_miss_food_insecure"] * c.hh.food_insecure)
                            missed = bool(rng.random() < pm)
                        missed_last = missed
                        if missed:
                            drift_left = int(g["thr_drift_weeks"])
                        if td <= self.T:
                            self._record_thr(c, td, not missed)
                if ill_left > 0:
                    s -= ill_rate
                    ill_left -= 1
                    if ill_left == 0:
                        ill_rate = 0.0
                if drift_left > 0:
                    s += g["thr_drift_per_week"]
                    drift_left -= 1
                if self._away(c.hh, w):
                    s += g["migration_drift_per_week"]
                if c.hh.food_insecure and w.month in g["lean_season_months"] and hero is None:
                    s += g["lean_season_drift_per_week"]
                x = g["ar_phi"] * x + float(rng.normal(0, g["ar_sigma"]))
                hz += float(rng.normal(0, g["haz_weekly_sd"]))
                c.weeks.append(w)
                val = c.mu + self._age_effect(age_m) + x + s
                if c.awc == HERO_AWC and hero is None:
                    # Demo-centre curation: the scripted cases are the only acute or rising ones at AWC-07.
                    # The floor ramps up over 90 days (a recovery, not a jump) and then holds.
                    val = max(val, self._demo_floor((self.T - w).days))
                c.whz.append(val)
                # curated infants at the demo centre are not stunted enough to trip the under-6-month flag
                c.hazs.append(max(hz, -1.3) if curated_infant else hz)

    @staticmethod
    def _demo_floor(days_before_today: int) -> float:
        hold, ramp, low, high = 120, 90, -3.5, -1.0
        if days_before_today <= hold:
            return high
        if days_before_today >= hold + ramp:
            return -math.inf
        return low + (high - low) * (hold + ramp - days_before_today) / ramp

    def _latent_at(self, c: Child, d: date) -> tuple[float, float]:
        if not c.weeks:
            return c.mu, c.haz
        idx = min(len(c.weeks) - 1, max(0, (d - c.weeks[0]).days // 7))
        return c.whz[idx], c.hazs[idx]

    # ------------------------------------------------------------------ records
    def _record_illness(self, c: Child, onset: date, kind: str, drop: float, reported: bool | None) -> None:
        if onset > self.T:
            return
        self.rows["illness_truth"].append({"truth_child_id": c.cid, "onset": onset, "type": kind,
                                           "truth_drop": round(drop, 3)})
        rep = reported if reported is not None else bool(self.rng.random() < self.cfg["programme"]["illness_reported"])
        if rep:
            rdate = onset + timedelta(days=int(self.rng.integers(0, 3)) if c.hero is None else 2)
            if rdate <= self.T:
                self.rows["ekavach_illness"].append({"_cid": c.cid, "report_date": rdate, "illness": kind,
                                                     "reported_by": "ASHA"})

    def _record_thr(self, c: Child, cycle: date, collected: bool) -> None:
        pickup = cycle + timedelta(days=int(self.rng.integers(0, 4))) if collected else None
        self.rows["thr"].append({"_cid": c.cid, "cycle_date": cycle, "collected": collected, "pickup_date": pickup})

    def _measure(self, c: Child, d: date, visit: str, whz: float | None = None, weight: float | None = None,
                 muac: int | None = None, allow_error: bool = True) -> dict[str, Any] | None:
        m = self.cfg["measurement"]
        rng = self.rng
        age_d = (d - c.dob).days
        if age_d < 0 or age_d / DAYS_PER_MONTH > 72:
            return None
        lat_whz, lat_haz = self._latent_at(c, d)
        # Demo-centre curation (see simulate): recent readings of non-scripted AWC-07 children are taken
        # with well-calibrated equipment, so noise alone cannot push them into the scripted cases' range.
        quiet = 0.35 if (c.awc == HERO_AWC and c.hero is None and (self.T - d).days <= 120) else 1.0
        if c.hero is not None:
            lat_haz = c.haz
        stature = stature_for_haz(c.sex, age_d, lat_haz)
        target_whz = whz if whz is not None else lat_whz
        if weight is None:
            w_true = weight_for_whz(c.sex, age_d, round(stature, 1), target_whz)
            if w_true is None:
                return None
            noise = 0.0 if c.hero is not None else quiet * float(rng.normal(0, m["weight_sd"]))
            w = round(w_true + noise, 1)
            heap = m["heaping_awcs"].get(c.awc)
            if heap and rng.random() < heap:
                w = round(round(w * 2) / 2, 1)
        else:
            w = weight
        h: float | None = round(stature + (0.0 if c.hero is not None else quiet * float(rng.normal(0, m["length_sd"]))), 1)
        if c.hero is None and rng.random() < m["height_missing"]:
            h = None
        mu_mm: int | None = muac
        if mu_mm is None and c.hero is None and 6 <= age_d / DAYS_PER_MONTH < 60 and rng.random() < m["muac_share"]:
            mz = m["muac_whz_coef"] * target_whz + quiet * float(rng.normal(0, m["muac_noise_sd"]))
            v = value_at_z("acfa", c.sex, max(91, age_d), mz)
            mu_mm = None if v is None else int(round(v * 10))
        err = ""
        if (allow_error and c.hero is None and rng.random() < m["gross_error_rate"]
                and not (c.awc == HERO_AWC and (self.T - d).days < 21)):
            err = str(rng.choice(["unit_slip", "digit_swap", "implausible_drop"]))
        row = {"_cid": c.cid, "date": d, "weight_kg": w, "height_cm": h, "muac_mm": mu_mm, "oedema": False,
               "visit": visit, "truth_error": "", "truth_whz": round(target_whz, 3)}
        if err:
            bad = dict(row)
            bad["truth_error"] = err
            if err == "unit_slip":
                bad["weight_kg"] = round(w * 10, 1)
            elif err == "digit_swap" and 1 <= w < 10 and int(round(w * 10)) % 10 not in (0, int(w)):
                bad["weight_kg"] = float(f"{int(round(w * 10)) % 10}.{int(w)}")
            else:
                bad["truth_error"] = "implausible_drop"
                bad["weight_kg"] = round(w * 0.68, 1)
            self.rows["measurements"].append(bad)
            if rng.random() < m["remeasure_after_error"]:
                d2 = d + timedelta(days=int(rng.integers(1, 3)))
                if d2 <= self.T:
                    good = dict(row)
                    good["date"] = d2
                    good["visit"] = "remeasure"
                    self.rows["measurements"].append(good)
            return bad
        self.rows["measurements"].append(row)
        return row

    def measurements(self) -> None:
        m = self.cfg["measurement"]
        rng = self.rng
        months = _month_iter(self.rec_start, self.T)
        for c in self.children:
            hero = c.hero
            if hero is not None:
                self._hero_measurements(c, hero, months)
                continue
            for y, mo in months:
                d = self.gm_date(c.awc, y, mo)
                if d > self.T or d < self.rec_start:
                    continue
                if c.awc == HERO_AWC and d == self.T:
                    continue  # GM session in progress at the demo centre; only Priya weighed so far
                if self._away(c.hh, d):
                    continue
                p_miss = m["gm_missed"] + (0.3 if _monday(d) in c.ill_weeks else 0.0)
                if rng.random() < p_miss:
                    continue
                row = self._measure(c, d, "gm")
                if row is None or row["truth_error"]:
                    continue
                z = zscores(c.sex, c.dob, d, row["weight_kg"], row["height_cm"], row["muac_mm"])
                st = nutrition_status(z.whz, row["muac_mm"], False, z.age_months)
                if st in ("SAM", "MAM") and rng.random() < m["sambhav_followup"]:
                    d2 = d + timedelta(days=int(rng.integers(14, 17)))
                    if d2 <= self.T and not (c.awc == HERO_AWC and d2 == self.T):
                        self._measure(c, d2, "home_visit", allow_error=False)

    def _hero_measurements(self, c: Child, hero: Hero, months: list[tuple[int, int]]) -> None:
        skip_after = date.fromisoformat(hero.skip_visits_after) if hero.skip_visits_after else None
        for y, mo in months:
            key = f"{y}-{mo:02d}"
            d = self.gm_date(c.awc, y, mo)
            if d > self.T or (skip_after is not None and d >= skip_after):
                continue
            if key in hero.weight_by_visit:
                self._measure(c, d, "gm", weight=hero.weight_by_visit[key], muac=hero.muac_by_visit.get(key),
                              allow_error=False)
            elif key in hero.whz_by_visit:
                self._measure(c, d, "gm", whz=hero.whz_by_visit[key], muac=hero.muac_by_visit.get(key),
                              allow_error=False)
        for iso, whz in hero.extra_visits.items():
            self._measure(c, date.fromisoformat(iso), "home_visit", whz=whz, allow_error=False)

    def hcm(self) -> None:
        pr = self.cfg["programme"]
        rng = self.rng
        days = [self.rec_start + timedelta(days=k) for k in range((self.T - self.rec_start).days)]
        workdays = [d for d in days if _is_workday(d)]
        for c in self.children:
            hero = c.hero
            absent_from = date.fromisoformat(hero.hcm_absent_from) if hero and hero.hcm_absent_from else None
            spell = 0
            for d in workdays:
                age_m = (d - c.dob).days / DAYS_PER_MONTH
                if age_m < 36 or age_m > 72:
                    continue
                if absent_from is not None and d >= absent_from:
                    present = False
                elif hero is not None:
                    # scripted children attend regularly until the scripted absence (draw kept for determinism)
                    present = bool(rng.random() < 0.93) or (absent_from is not None and (absent_from - d).days <= 14)
                elif self._away(c.hh, d):
                    present = False
                elif spell > 0:
                    present = False
                    spell -= 1
                else:
                    p = pr["hcm_present_ill"] if _monday(d) in c.ill_weeks else pr["hcm_present"]
                    present = bool(rng.random() < p)
                    if rng.random() < 0.006:
                        spell = int(rng.integers(2, 6))
                self.rows["hcm"].append({"_cid": c.cid, "date": d, "present": present})

    def vaccines(self) -> None:
        rng = self.rng
        for c in self.children:
            slow = rng.random() < 0.10
            for name, due_days in VACCINES:
                due = c.dob + timedelta(days=due_days)
                if due > self.T:
                    continue
                if rng.random() < (0.10 if slow else 0.03):
                    given = None
                else:
                    delay = int(rng.exponential(55 if slow else 10))
                    given = due + timedelta(days=delay)
                    if given > self.T:
                        given = None
                self.rows["uwin_vaccines"].append({"_cid": c.cid, "vaccine": name, "due_date": due,
                                                   "given_date": given})

    # ------------------------------------------------------------------ sources & identities
    def identities(self) -> None:
        pr, mess = self.cfg["programme"], self.cfg["messiness"]
        rng = self.rng
        typo = mess["typo_rate"]
        village_of = {a["num"]: a["village"] for a in self.awcs}
        hh_fid: dict[str, str] = {}
        src_of: dict[str, dict[str, list[str]]] = {}

        def add(source: str, c: Child, **kw: Any) -> str:
            sid = self._next({"pt": "PT", "frs": "FRS", "ekavach": "EKV", "uwin": "UWN", "family_id": "FID"}[source])
            rec = {"source": source, "src_id": sid, "given_raw": None, "mother_raw": None, "father_raw": None,
                   "dob_raw": None, "sex_raw": None, "awc_raw": None, "village_raw": None, "phone_hash": None,
                   "truth_child_id": c.cid}
            rec.update(kw)
            self.rows["source_records"].append(rec)
            src_of.setdefault(c.cid, {}).setdefault(source, []).append(sid)
            return sid

        for c in self.children:
            hh, h = c.hh, c.hero
            ov = h.sources if h else {}
            phone = hh.phone
            alt_phone = ms.phone_number(rng) if rng.random() < mess["phone_changed"] else phone
            clean = h is not None
            var = (lambda s: s) if clean else (lambda s: ms.latin_variant(rng, s, typo))
            # Poshan Tracker: every enrolled child
            add("pt", c, given_raw=c.given.latin if clean or rng.random() < 0.7 else var(c.given.latin),
                mother_raw=hh.mother.latin + (f" {hh.surname.latin}" if rng.random() < 0.3 else ""),
                dob_raw=ms.fmt_dob(c.dob, "iso"), sex_raw=c.sex, awc_raw=ms.AWC_STYLES["pt"](c.awc),
                phone_hash=ms.phone_hash(phone) if rng.random() < 0.9 else None)
            if not clean and rng.random() < mess["pt_duplicate"]:
                dup_dob = c.dob + timedelta(days=int(rng.choice([0, 0, 1, -1, 30])))
                add("pt", c, given_raw=var(c.given.latin), mother_raw=var(hh.mother.latin),
                    dob_raw=ms.fmt_dob(dup_dob, "iso"), sex_raw=c.sex, awc_raw=ms.AWC_STYLES["pt"](c.awc),
                    phone_hash=None)
            # FRS: children who were 6-72 months at some point in the window
            age_end = (self.T - c.dob).days / DAYS_PER_MONTH
            if age_end >= 6 and rng.random() < pr["frs_coverage"]:
                add("frs", c, given_raw=var(c.given.latin) if not clean else (
                    "Arav" if h and h.key == "aarav" else c.given.latin),
                    mother_raw=var(hh.mother.latin) if not clean else hh.mother.latin,
                    dob_raw=ms.fmt_dob(c.dob, "dmy_slash"), sex_raw="Female" if c.sex == "F" else "Male",
                    awc_raw=ms.AWC_STYLES["frs"](c.awc),
                    phone_hash=ms.phone_hash(alt_phone) if rng.random() < 0.5 else None)
            # eKavach: Devanagari names, father's name, dd-mm-yyyy with occasional day-month swap
            if clean or rng.random() < pr["ekavach_coverage"]:
                dob_raw = ms.fmt_dob(c.dob, "dmy_dash")
                if not clean and c.dob.day <= 12 and c.dob.day != c.dob.month and rng.random() < mess["ekavach_daymonth_swap"]:
                    dob_raw = ms.swap_day_month(c.dob)
                add("ekavach", c, given_raw=c.given.deva, father_raw=hh.father.deva,
                    mother_raw=hh.mother.deva if rng.random() < 0.5 else None,
                    dob_raw=dob_raw, sex_raw="स्त्री" if c.sex == "F" else "पुरुष",
                    awc_raw=ms.AWC_STYLES["ekavach"](c.awc),
                    phone_hash=ms.phone_hash(phone) if rng.random() < 0.4 else None)
            # U-WIN: immunisation registry; infants sometimes registered as "Baby of <mother>"
            if clean or rng.random() < pr["uwin_coverage"]:
                given = ov.get("uwin", {}).get("given_latin")
                if given is None:
                    young = (c.dob >= date(2024, 1, 1))
                    given = (f"Baby of {hh.mother.latin}" if (not clean and young and rng.random() < mess["baby_of_name_uwin"])
                             else (c.given.latin if clean else var(c.given.latin)))
                uphone = ov.get("uwin", {}).get("phone", phone) if "uwin" in ov else phone
                add("uwin", c, given_raw=given, mother_raw=f"{hh.mother.latin} Devi" if rng.random() < 0.5 else hh.mother.latin,
                    dob_raw=ms.fmt_dob(c.dob, "iso"), sex_raw=c.sex, awc_raw=ms.AWC_STYLES["uwin"](c.awc),
                    phone_hash=ms.phone_hash(uphone) if uphone and rng.random() < 0.8 else None)
            # Family ID: household register; honorifics, father as head, often year-only DOB, village not AWC
            if clean or rng.random() < pr["family_id_coverage"]:
                if hh.hh_id not in hh_fid:
                    fid_hh = self._next("FHH", 5)
                    hh_fid[hh.hh_id] = fid_hh
                    self.rows["family_households"].append({
                        "fid_hh_id": fid_hh, "village_raw": village_of[c.awc],
                        "head_raw": f"{hh.father.latin} {hh.surname.latin}", "size": hh.size,
                        "migration_flag": hh.migration, "phone_hash": ms.phone_hash(phone),
                        "truth_hh_id": hh.hh_id, "audit_social_group": hh.social_group})
                    if hh.sibling_sam and hh.sibling_name is not None and hh.sibling_sam_year:
                        sib_id = self._next("FID")
                        sib_dob = date(hh.sibling_sam_year - 2, 6, 1)
                        self.rows["family_members"].append({
                            "fid_member_id": sib_id, "fid_hh_id": fid_hh,
                            "name_raw": f"{hh.sibling_name.latin} {'Kumari' if hh.sibling_relation_en == 'elder sister' else 'Kumar'}",
                            "relation": "daughter" if hh.sibling_relation_en == "elder sister" else "son",
                            "dob_raw": str(sib_dob.year), "sex_raw": "F" if hh.sibling_relation_en == "elder sister" else "M",
                            "in_awc_age": False})
                        self.rows["ekavach_sam_history"].append({
                            "fid_member_id": sib_id, "treated_year": hh.sibling_sam_year, "facility": "NRC",
                            "relation_hi": hh.sibling_relation_hi, "relation_en": hh.sibling_relation_en})
                hon = "Kumari" if c.sex == "F" else "Kumar"
                given_fid = f"{c.given.latin if clean else var(c.given.latin)}" + (f" {hon}" if rng.random() < 0.6 or clean else "")
                year_only = (not clean) and rng.random() < mess["family_id_year_only"]
                sid = add("family_id", c, given_raw=given_fid, father_raw=f"{hh.father.latin} {hh.surname.latin}",
                          mother_raw=f"{hh.mother.latin} Devi",
                          dob_raw=ms.fmt_dob(c.dob, "year" if year_only else "dmy_slash"),
                          sex_raw="पुरुष" if c.sex == "M" else "स्त्री", village_raw=village_of[c.awc],
                          phone_hash=ms.phone_hash(phone) if rng.random() < 0.85 else None)
                self.rows["family_members"].append({
                    "fid_member_id": sid, "fid_hh_id": hh_fid[hh.hh_id], "name_raw": given_fid,
                    "relation": "daughter" if c.sex == "F" else "son", "dob_raw": None, "sex_raw": c.sex,
                    "in_awc_age": True})
        self._src_of = src_of

    def attach_source_ids(self) -> None:
        """Replace hidden child ids in transactional rows with the id of the source record that logged them."""
        rng = self.rng
        dup_span: dict[str, tuple[date, date]] = {}
        for cid, srcs in self._src_of.items():
            if len(srcs.get("pt", [])) > 1:
                start = self.rec_start + timedelta(days=int(rng.integers(60, 240)))
                dup_span[cid] = (start, start + timedelta(days=int(rng.integers(30, 120))))

        def src(cid: str, source: str) -> str | None:
            ids = self._src_of.get(cid, {}).get(source)
            return ids[0] if ids else None

        meas = []
        for r in self.rows["measurements"]:
            cid = r.pop("_cid")
            sid = src(cid, "pt")
            if cid in dup_span and dup_span[cid][0] <= r["date"] <= dup_span[cid][1]:
                sid = self._src_of[cid]["pt"][1]
            meas.append({"src_id": sid, **r, "truth_child_id": cid})
        self.rows["measurements"] = meas
        for table, source in (("thr", "frs"), ("hcm", "frs"), ("ekavach_illness", "ekavach"), ("uwin_vaccines", "uwin")):
            out = []
            for r in self.rows[table]:
                cid = r.pop("_cid")
                sid = src(cid, source)
                if sid is None:
                    continue  # child absent from this source system: the signal is simply missing
                out.append({"src_id": sid, **r})
            self.rows[table] = out
        for c in self.children:
            e = src(c.cid, "ekavach")
            if e:
                self.rows["ekavach_birth"].append({"src_id": e, "birth_weight_kg": c.birth_weight})
            if c.hero:
                for ev in c.hero.events:
                    self.rows["app_events"].append({"truth_child_id": c.cid, "pt_src_id": src(c.cid, "pt"),
                                                    "hero": c.hero.key, **{k: v for k, v in ev.items()}})

    # ------------------------------------------------------------------ outputs
    def run(self) -> dict[str, Any]:
        self.build_awcs()
        self.build_population()
        self.simulate()
        self.measurements()
        self.hcm()
        self.vaccines()
        self.identities()
        self.attach_source_ids()
        children = [{
            "truth_child_id": c.cid, "truth_hh_id": c.hh.hh_id, "awc": f"AWC-{c.awc:02d}", "sex": c.sex, "dob": c.dob,
            "given_latin": c.given.latin, "given_deva": c.given.deva, "lbw": c.lbw, "birth_weight": c.birth_weight,
            "truth_mu": round(c.mu, 3), "truth_haz": round(c.haz, 3), "hero": c.hero.key if c.hero else None,
            "audit_social_group": c.hh.social_group, "food_insecure": c.hh.food_insecure,
            "migration": c.hh.migration, "sibling_sam": c.hh.sibling_sam,
        } for c in self.children]
        return {"awcs": self.awcs, "children_truth": children, **self.rows}


def _summary(out: dict[str, Any], demo_today: date) -> dict[str, Any]:
    meas = pd.DataFrame(out["measurements"])
    kids = pd.DataFrame(out["children_truth"]).set_index("truth_child_id")
    recent = meas[(meas["truth_error"] == "") & (meas["date"] > demo_today - timedelta(days=31))]
    recent = recent.sort_values("date").groupby("truth_child_id").tail(1)
    whz, haz, n = [], [], 0
    for r in recent.itertuples():
        k = kids.loc[r.truth_child_id]
        z = zscores(k["sex"], k["dob"], r.date, r.weight_kg, None if pd.isna(r.height_cm) else r.height_cm)
        if z.age_months is None or z.age_months >= 60:
            continue
        n += 1
        if z.whz is not None:
            whz.append(z.whz)
        if z.haz is not None:
            haz.append(z.haz)
    whz_a, haz_a = np.array(whz), np.array(haz)
    active = kids[(pd.to_datetime(kids["dob"]) <= pd.Timestamp(demo_today))
                  & ((pd.Timestamp(demo_today) - pd.to_datetime(kids["dob"])).dt.days / DAYS_PER_MONTH <= 72)]
    return {
        "synthetic": True,
        "demo_today": demo_today.isoformat(),
        "n_awc": len(out["awcs"]),
        "children_ever": len(kids),
        "children_active": int(len(active)),
        "measurements": int(len(meas)),
        "gross_errors_injected": int((meas["truth_error"] != "").sum()),
        "last_month_children_0_59m": n,
        "wasting_prevalence": round(float((whz_a < -2).mean()), 4),
        "severe_wasting_prevalence": round(float((whz_a < -3).mean()), 4),
        "stunting_prevalence": round(float((haz_a < -2).mean()), 4),
        "illness_episodes": len(out["illness_truth"]),
        "illness_reported": len(out["ekavach_illness"]),
        "thr_cycles": len(out["thr"]),
        "hcm_days": len(out["hcm"]),
        "source_records": len(out["source_records"]),
        "source_counts": pd.DataFrame(out["source_records"])["source"].value_counts().to_dict(),
    }


def write_artifacts(out: dict[str, Any], demo_today: date, data_dir: Path) -> dict[str, Any]:
    data_dir.mkdir(parents=True, exist_ok=True)
    (data_dir / "awcs.json").write_text(json.dumps(out["awcs"], ensure_ascii=False, indent=1), encoding="utf-8", newline="\n")
    for name, rows in out.items():
        if name == "awcs":
            continue
        df = pd.DataFrame(rows)
        for col in df.columns:
            if df[col].dtype == object and len(df) and isinstance(df[col].dropna().iloc[0] if df[col].notna().any() else None, date):
                df[col] = pd.to_datetime(df[col])
        df.to_parquet(data_dir / f"{name}.parquet", index=False, compression="zstd")
    summary = _summary(out, demo_today)
    (data_dir / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8", newline="\n")
    return summary


def main() -> dict[str, Any]:
    cfg = load_config()
    demo_today = get_settings().demo_today
    out = Generator(cfg, demo_today).run()
    summary = write_artifacts(out, demo_today, get_settings().artifacts_dir / "data")
    print(json.dumps(summary, ensure_ascii=False, indent=1))
    return summary


if __name__ == "__main__":
    main()
