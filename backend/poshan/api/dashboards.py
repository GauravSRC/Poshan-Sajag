"""Sector (Mukhya Sevika) and block (CDPO) dashboards. Aggregates only: no names in the centre tables.

All figures are computed from the synthetic demo data and labelled as such.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from datetime import date, datetime, timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from poshan.actions import engine
from poshan.api import service
from poshan.api.security import Principal
from poshan.core import store
from poshan.core.audit import audit
from poshan.core.clock import get_clock
from poshan.core.models import AWC, Action, Child, Escalation, Handoff, LinkReview, MeasurementRow
from poshan.risk.assess import Assessment

SAFETY_SAM = ("R-SAM-COMP", "R-SAM-APPETITE", "R-SAM-PASS")
TIER_KEYS = ("sam", "u6", "check", "mam", "rising", "watch", "ok")


def _centre_rows(db: Session, awcs: list[AWC], today: date, on: bool) -> tuple[list[dict[str, Any]],
                                                                               dict[str, Assessment], list[Child]]:
    ids = [a.id for a in awcs]
    children = store.children_in(db, ids)
    _, assessments = service.assess_rows(db, children, today, on)
    tiers: dict[str, Counter[str]] = defaultdict(Counter)
    for c in children:
        tiers[c.awc][assessments[c.id].tier] += 1
    pending = list(db.scalars(select(Action).where(Action.awc.in_(ids), Action.status == "pending")))
    escs = list(db.scalars(select(Escalation).where(Escalation.awc.in_(ids), Escalation.status != "resolved")))
    reviews = Counter(db.scalars(select(LinkReview.awc).where(LinkReview.awc.in_(ids), LinkReview.decision.is_(None))))
    rows = []
    for a in awcs:
        mine = [x for x in pending if x.awc == a.id and (on or not x.ai_driven)]
        open_sam = sum(1 for x in mine if x.rule_id in SAFETY_SAM)
        overdue = sum(1 for x in mine if x.due < today)
        esc = [e for e in escs if e.awc == a.id]
        dq = a.dq or {}
        flags = []
        if open_sam:
            flags.append({"code": "open_sam", "hi": f"{open_sam} SAM खुला", "en": f"{open_sam} open SAM"})
        if overdue:
            flags.append({"code": "overdue", "hi": f"{overdue} बकाया", "en": f"{overdue} overdue"})
        if dq.get("heaping_flag"):
            flags.append({"code": "heaping", "hi": "वज़न 0/5 पर अटके (heaping)",
                          "en": f"Heaping: {round(100 * dq.get('heaping_share', 0))}% of weights end in .0/.5"})
        for e in esc:
            if e.kind == "SAM_REFERRAL_48H":
                since = datetime.fromisoformat((e.detail or {}).get("pending_since") or e.created_at.isoformat())
                h = round((get_clock().now() - since).total_seconds() / 3600)
                flags.append({"code": "referral_escalated", "hi": f"रेफ़रल {h} घंटे से लंबित → बढ़ाया गया",
                              "en": f"Referral pending {h} h → escalated"})
        t = tiers[a.id]
        rows.append({
            "awc": a.id, "village": a.village, "village_hi": a.village_hi, "sector": a.sector,
            "lat": a.lat, "lon": a.lon, "capacity": a.capacity, "children": sum(t.values()),
            "tiers": {k: t.get(k, 0) for k in TIER_KEYS},
            "open_sam": open_sam, "overdue": overdue, "due_today": sum(1 for x in mine if x.due == today),
            "dq_score": dq.get("score"), "heaping_share": dq.get("heaping_share"), "heaping_flag": bool(dq.get("heaping_flag")),
            "escalations_open": len(esc), "link_reviews": reviews.get(a.id, 0), "flags": flags,
        })
    return rows, assessments, children


def sector_dashboard(db: Session, user: Principal, sector: str) -> dict[str, Any]:
    service._sweep(db)
    today = get_clock().today()
    on = service.ai_on(db)
    awcs = list(db.scalars(select(AWC).where(AWC.sector == sector).order_by(AWC.id)))
    rows, _, _ = _centre_rows(db, awcs, today, on)
    escs = [e for e in service.visible_escalations(db, user) if e.sector == sector]
    names = {c.id: store.display_name(c) for c in db.scalars(select(Child).where(Child.id.in_({e.child_id for e in escs})))}
    handoffs_pending = db.scalar(select(func.count(Handoff.id)).where(Handoff.sector == sector,
                                                                       Handoff.status == "sent")) or 0
    audit(db, user.id, user.role, "read", "sector_dashboard", sector, "supervision")
    db.commit()   # last database call: the connection goes back to the pool here, in the handler thread
    return {"synthetic": True, "sector": sector, "date": today.isoformat(), "ai_ranking": on, "centres": rows,
            "totals": _totals(rows),
            "escalations": [service.escalation_view(e, names.get(e.child_id)) for e in escs],
            "handoffs_pending": handoffs_pending}


def _totals(rows: list[dict[str, Any]]) -> dict[str, Any]:
    tot: dict[str, Any] = {k: sum(r[k] for r in rows) for k in ("children", "open_sam", "overdue", "due_today",
                                                                 "escalations_open", "link_reviews")}
    tot["tiers"] = {k: sum(r["tiers"][k] for r in rows) for k in TIER_KEYS}
    scored = [r for r in rows if r["dq_score"] is not None]
    tot["dq_score_mean"] = round(sum(r["dq_score"] for r in scored) / len(scored), 1) if scored else None
    return tot


def _pct(n: int, d: int) -> float | None:
    return None if d == 0 else round(100 * n / d, 1)


def block_dashboard(db: Session, user: Principal, block: str) -> dict[str, Any]:
    service._sweep(db)
    clock = get_clock()
    today = clock.today()
    on = service.ai_on(db)
    awcs = list(db.scalars(select(AWC).where(AWC.block == block).order_by(AWC.id)))
    rows, assessments, children = _centre_rows(db, awcs, today, on)

    # coverage and status among children with a valid reading in the last 30 days
    def latest(c: Child) -> dict[str, Any]:
        return assessments[c.id].latest or {}

    measured = [c for c in children
                if latest(c).get("date") and (today - date.fromisoformat(latest(c)["date"])).days <= 30]
    status = Counter(assessments[c.id].status for c in measured)
    stunted = sum(1 for c in measured if latest(c).get("haz") is not None and latest(c)["haz"] < -2)

    week0 = today - timedelta(days=today.weekday())
    weeks = []
    for i in range(3, -1, -1):
        start = week0 - timedelta(weeks=i)
        end = start + timedelta(days=7)
        n_meas = db.scalar(select(func.count(MeasurementRow.id)).where(MeasurementRow.on >= start,
                                                                       MeasurementRow.on < end)) or 0
        done = db.scalar(select(func.count(Action.id)).where(Action.status == "done", Action.closed_at >= start,
                                                             Action.closed_at < end)) or 0
        raised = db.scalar(select(func.count(Action.id)).where(Action.created_at >= start, Action.created_at < end,
                                                               Action.rule_id != "R-FU")) or 0
        weeks.append({"week_start": start.isoformat(), "measurements": n_meas, "actions_raised": raised,
                      "actions_done": done})

    acts_30 = list(db.scalars(select(Action).where(Action.created_at >= today - timedelta(days=30))))
    misses = sum(a.misses for a in acts_30)
    done_30 = sum(1 for a in acts_30 if a.status == "done")
    equity = _equity(children, assessments)
    referrals_pending = db.scalar(select(func.count(Handoff.id)).where(Handoff.status == "sent")) or 0
    audit(db, user.id, user.role, "read", "block_dashboard", block, "block review")
    db.commit()   # last database call
    return {
        "synthetic": True, "block": block, "date": today.isoformat(), "ai_ranking": on,
        "kpis": {
            "children": len(children), "centres": len(awcs),
            "measured_30d_pct": _pct(len(measured), len(children)),
            "sam_pct": _pct(status.get("SAM", 0), len(measured)), "mam_pct": _pct(status.get("MAM", 0), len(measured)),
            "stunting_pct": _pct(stunted, len(measured)),
            "open_sam": sum(r["open_sam"] for r in rows), "overdue": sum(r["overdue"] for r in rows),
            "escalations_open": sum(r["escalations_open"] for r in rows),
            "referrals_pending": referrals_pending,
            "followup_done_30d": done_30, "followup_missed_30d": misses,
            "followup_completion_pct": _pct(done_30, done_30 + misses),
            "dq_score_mean": _totals(rows)["dq_score_mean"],
        },
        "report_card": weeks,
        "sectors": _by_sector(rows),
        "centres": rows,
        "equity": equity,
        "note": "Synthetic demo data. Prevalence here reflects the simulated block, not any real population.",
    }


def _by_sector(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    out = []
    for sec in sorted({r["sector"] for r in rows}):
        rs = [r for r in rows if r["sector"] == sec]
        out.append({"sector": sec, "centres": len(rs), **_totals(rs)})
    return out


def _equity(children: list[Child], assessments: dict[str, Assessment]) -> dict[str, Any]:
    """Share of children flagged (any non-ok tier) by sex and by the synthetic social group."""
    out: dict[str, Any] = {}
    for name, key in (("sex", lambda c: c.sex), ("social_group", lambda c: c.audit_social_group or "unlinked")):
        groups: dict[str, list[Child]] = defaultdict(list)
        for c in children:
            groups[str(key(c))].append(c)
        out[name] = [{"group": g, "children": len(cs),
                      "flagged_pct": _pct(sum(1 for c in cs if assessments[c.id].tier != "ok"), len(cs)),
                      "sam_mam_pct": _pct(sum(1 for c in cs if assessments[c.id].tier in ("sam", "mam")), len(cs))}
                     for g, cs in sorted(groups.items())]
    out["note"] = ("Monitoring view: social group is synthetic and used only for this equity check and the "
                   "fairness audit; it is never a model input.")
    return out


def rule_label(rule_id: str) -> str:
    return str(engine.rule(rule_id)["text"]["en"])
