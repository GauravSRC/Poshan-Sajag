"""Create tables and seed the database from artifacts/seed/block.json.gz, idempotently.

A database is re-seeded only when the bundle hash, the identity-key fingerprint or the schema version
changed (or on an explicit demo reset). The seeded action history is deterministic: each child's
current decision-table action, plus a few scripted states that the demo relies on (two overdue
follow-ups at AWC-07, Deepak's SAM referral raised 52 h ago at AWC-15, missed follow-ups elsewhere).
"""

from __future__ import annotations

import gzip
import hashlib
import json
import sys
import time
from datetime import date, datetime, timedelta
from datetime import time as dtime
from functools import lru_cache
from pathlib import Path
from typing import Any

from sqlalchemy import insert, select
from sqlalchemy.orm import Session

from poshan.actions import engine, escalation, followups
from poshan.core import flags, store
from poshan.core.audit import audit
from poshan.core.childrec import child_data
from poshan.core.clock import get_clock
from poshan.core.config import get_settings
from poshan.core.db import Base, get_engine, reset_engine, session_factory
from poshan.core.logging import get_logger, log_event
from poshan.core.models import AWC, Child, LinkReview, MeasurementRow, Meta, User
from poshan.integrity import service as integrity
from poshan.privacy.crypto import encrypt_json, key_fingerprint
from poshan.risk.assess import assess
from poshan.risk.model import get_model

log = get_logger("poshan.seed")
SCHEMA_VERSION = "10.1"
BLOCK = "BLK-01"
DEMO_PIN = "1234"

# Scripted demo states (child id -> created at, relative to DEMO_TODAY).
SCRIPTED_CREATED = {
    "PS-07-0001": (0, dtime(8, 30)),    # Priya: appetite test failed this morning -> NRC referral today
    "PS-07-0002": (-5, dtime(9, 0)),    # Aarav: raised after the second missed THR (due 6 Dec, now overdue)
    "PS-07-0003": (-4, dtime(10, 0)),   # Sana: raised when the ASHA illness report synced (due 6 Dec, overdue)
}
DEEPAK = "PS-15-0001"                   # SAM referral raised 52 h before "now" -> escalates to CDPO + ANM
DEEPAK_HOURS = 52

AWW_NAMES = [("Rekha", "रेखा"), ("Savitri", "सावित्री"), ("Kamla", "कमला"), ("Usha", "उषा"), ("Pushpa", "पुष्पा"),
             ("Shanti", "शांति"), ("Sunita", "सुनीता"), ("Kiran", "किरण"), ("Asha", "आशा"), ("Manju", "मंजू"),
             ("Sarita", "सरिता"), ("Geeta", "गीता"), ("Lalita", "ललिता"), ("Suman", "सुमन"), ("Nirmala", "निर्मला"),
             ("Radha", "राधा"), ("Shobha", "शोभा"), ("Vimla", "विमला"), ("Anita", "अनीता"), ("Pooja", "पूजा")]
STAFF = [
    # id, name, name_hi, role, sector, featured
    ("sup-sec3", "Meena", "मीना", "supervisor", "SEC-3", True),
    ("sup-sec4", "Farida", "फ़रीदा", "supervisor", "SEC-4", True),
    ("cdpo", "Anjali Verma", "अंजलि वर्मा", "cdpo", None, True),
    ("anm-sec3", "Kavita", "कविता", "anm", "SEC-3", False),
    ("anm-sec4", "Shabnam", "शबनम", "anm", "SEC-4", True),
    ("admin", "Judge / Admin", "निर्णायक / एडमिन", "admin", None, True),
]


def bundle_path() -> Path:
    return get_settings().artifacts_dir / "seed" / "block.json.gz"


@lru_cache(maxsize=1)
def bundle_hash() -> str:
    return hashlib.sha256(bundle_path().read_bytes()).hexdigest()[:16]


def load_bundle() -> dict[str, Any]:
    data: dict[str, Any] = json.loads(gzip.decompress(bundle_path().read_bytes()))
    return data


def pin_hash(user_id: str, pin: str) -> str:
    salt = hashlib.sha256(f"poshan-demo:{user_id}".encode()).digest()[:16]
    return "pbkdf2$" + hashlib.pbkdf2_hmac("sha256", pin.encode(), salt, 60_000).hex()


def wanted_meta() -> dict[str, str]:
    return {"seed_hash": bundle_hash(), "key_fp": key_fingerprint(), "schema": SCHEMA_VERSION,
            "model_version": get_model().version, "demo_today": get_settings().demo_today.isoformat()}


def is_current(db: Session) -> bool:
    try:
        have = {m.key: m.value for m in db.scalars(select(Meta))}
    except Exception:
        return False
    return all(have.get(k) == v for k, v in wanted_meta().items())


def ensure_seeded(force: bool = False) -> bool:
    """Create tables and seed if needed. Returns True when a (re-)seed happened."""
    eng = get_engine()
    Base.metadata.create_all(eng)
    with session_factory()() as db:
        if not force and is_current(db):
            return False
    t0 = time.perf_counter()
    Base.metadata.drop_all(eng)
    Base.metadata.create_all(eng)
    store.clear()
    escalation.reset_throttle()
    with session_factory()() as db:
        counts = _seed(db)
        db.commit()
    log_event(log, "seeded", seconds=round(time.perf_counter() - t0, 2), **counts)
    return True


def _users(bundle: dict[str, Any]) -> list[dict[str, Any]]:
    out = []
    for a in bundle["awcs"]:
        n = int(a["num"])
        name, name_hi = AWW_NAMES[(n - 1) % len(AWW_NAMES)]
        uid = f"aww-{n:02d}"
        out.append({"id": uid, "name": name, "name_hi": name_hi, "role": "aww", "awc": a["awc"], "sector": a["sector"],
                    "block": BLOCK, "pin_hash": pin_hash(uid, DEMO_PIN), "featured": a["awc"] == "AWC-07"})
    for uid, name, name_hi, role, sector, featured in STAFF:
        out.append({"id": uid, "name": name, "name_hi": name_hi, "role": role, "awc": None, "sector": sector,
                    "block": BLOCK, "pin_hash": pin_hash(uid, DEMO_PIN), "featured": featured})
    return out


def _child_row(c: dict[str, Any]) -> dict[str, Any]:
    return {"id": c["id"], "awc": c["awc"], "sex": c["sex"], "dob": date.fromisoformat(c["dob"]),
            "identity_enc": encrypt_json(c["identity"]), "audit_social_group": c.get("audit_social_group"),
            "lbw": c.get("lbw"), "birth_weight": c.get("birth_weight"), "household": c.get("household") or {},
            "sources": c.get("sources") or {}, "thr": c.get("thr") or [], "illness": c.get("illness") or [],
            "vaccines": c.get("vaccines") or [], "hcm": c.get("hcm") or {}, "events": c.get("events") or [],
            "data_version": 1}


def _measurement_rows(c: dict[str, Any]) -> list[dict[str, Any]]:
    return [{"id": m["mid"], "child_id": c["id"], "client_id": None, "on": date.fromisoformat(m["on"]),
             "weight_kg": m.get("w"), "height_cm": m.get("h"), "muac_mm": m.get("muac"),
             "oedema": bool(m.get("oedema")), "status": m.get("status", "ok"), "codes": m.get("codes") or [],
             "confirmed": False, "superseded_on": date.fromisoformat(m["sup"]) if m.get("sup") else None,
             "corrects": None, "height_carried": False, "z": m.get("z"), "source": "seed", "created_by": None,
             "created_at": None} for m in c["measurements"]]


def _h(cid: str, salt: str) -> int:
    return int(hashlib.sha256(f"{salt}:{cid}".encode()).hexdigest()[:8], 16)


def _missed(cid: str, awc: str, rule_id: str) -> bool:
    return awc != "AWC-07" and engine.class_of(rule_id) == "rising" and _h(cid, "missed") % 9 == 0


def _seed(db: Session) -> dict[str, int]:
    bundle = load_bundle()
    clock = get_clock()
    today, now = clock.today(), clock.now()
    morning = datetime.combine(today, dtime(7, 0))
    sectors = {a["awc"]: a["sector"] for a in bundle["awcs"]}

    db.execute(insert(AWC), [{"id": a["awc"], "num": a["num"], "sector": a["sector"], "block": BLOCK,
                              "village": a["village"], "village_hi": a["village_hi"], "lat": a["lat"], "lon": a["lon"],
                              "capacity": a.get("capacity", 5), "gm_day": a["gm_day"], "thr_day": a["thr_day"],
                              "dq": bundle["dq_centres"].get(a["awc"], {})} for a in bundle["awcs"]])
    db.execute(insert(User), _users(bundle))
    db.execute(insert(Child), [_child_row(c) for c in bundle["children"]])
    mrows = [r for c in bundle["children"] for r in _measurement_rows(c)]
    for i in range(0, len(mrows), 2000):
        db.execute(insert(MeasurementRow), mrows[i:i + 2000])
    cards = []
    for card in bundle["review_cards"]:
        awc = card["left"].get("awc")
        cards.append({"card_id": card["card_id"], "awc": f"AWC-{int(awc):02d}" if awc else "AWC-01", "card": card})
    if cards:
        db.execute(insert(LinkReview), cards)
    flags.ensure(db)
    db.flush()
    integrity.seed_demo(db, today)

    model = get_model()
    created_actions: list[tuple[Any, Any, Any]] = []
    for c in bundle["children"]:
        cd = child_data(c)
        a = assess(cd, today, model)
        d = engine.resolve(cd, a)
        if d is None:
            continue
        if c["id"] in SCRIPTED_CREATED:
            offset, at = SCRIPTED_CREATED[c["id"]]
            created = datetime.combine(today + timedelta(days=offset), at)
        elif c["id"] == DEEPAK:
            created = now - timedelta(hours=DEEPAK_HOURS)
        elif _missed(c["id"], c["awc"], d.rule_id):
            # raised long enough ago for two visits to have been attempted and missed
            created = morning - timedelta(days=int(engine.rule(d.rule_id)["due_days"]) + 6)
        elif c["awc"] != "AWC-07" and engine.class_of(d.rule_id) in ("mam", "rising") and _h(c["id"], "overdue") % 6 == 0:
            created = morning - timedelta(days=10 + _h(c["id"], "age") % 6)
        else:
            created = morning
        act = engine.create_action(db, cd, sectors[c["awc"]], d, created, "system", created_at=created, bulk=True)
        created_actions.append((cd, d, act))
    db.flush()
    for cd, d, act in created_actions:
        engine.add_handoff(db, cd, sectors[cd.awc], act)
        if _missed(cd.child_id, cd.awc, d.rule_id):
            # two home visits that could not happen -> re-scheduled twice -> escalated to the Mukhya Sevika
            first = act.created_at + timedelta(days=int(engine.rule(d.rule_id)["due_days"]), hours=4)
            followups.not_done(db, act, sectors[cd.awc], "away", first, "system", "system")
            followups.not_done(db, act, sectors[cd.awc], "away", first + timedelta(days=2), "system", "system")
    n_actions = len(created_actions)
    audit(db, "system", "system", "seed", "block", BLOCK, "demo seed from synthetic artifacts",
          {"bundle": bundle_hash(), "actions": n_actions}, at=now)
    escalation.sweep(db, now, sectors, force=True)
    for k, v in wanted_meta().items():
        db.add(Meta(key=k, value=v))
    db.add(Meta(key="seeded_at", value=now.isoformat(timespec="seconds")))
    return {"awcs": len(bundle["awcs"]), "children": len(bundle["children"]), "measurements": len(mrows),
            "actions": n_actions, "review_cards": len(cards)}


def seeded_at(db: Session) -> str | None:
    m = db.get(Meta, "seeded_at")
    return m.value if m else None


def prebuild() -> bool:
    """Build step on the host: write the demo SQLite file into the deployed directory, so that a restart finds
    it current and is ready at once. A hosted database is left alone: a build must never drop its tables."""
    if not get_settings().is_sqlite:
        log.info("prebuild: DATABASE_URL is not SQLite, nothing to build")
        return False
    ensure_seeded(force=True)
    with get_engine().connect() as conn:  # fold the write-ahead log back into the one file
        conn.exec_driver_sql("PRAGMA wal_checkpoint(TRUNCATE)")
    reset_engine()
    return True


def main(argv: list[str] | None = None) -> None:
    from poshan.core.logging import configure_logging

    configure_logging()
    if "--prebuild" in (sys.argv[1:] if argv is None else argv):
        print("prebuilt" if prebuild() else "skipped")
        return
    print("re-seeded" if ensure_seeded(force=True) else "already current")


if __name__ == "__main__":
    from poshan.core.lean import import_lightgbm

    import_lightgbm()  # same import order as the server (see api/main.py)
    main()
