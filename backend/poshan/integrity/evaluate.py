"""Score the signals against the planted synthetic patterns. `python -m poshan.integrity.evaluate`"""

from __future__ import annotations

import json
from typing import Any

from sqlalchemy import select

from poshan.core.clock import get_clock
from poshan.core.config import get_settings
from poshan.core.db import session_factory
from poshan.core.models import AWC
from poshan.integrity import service, signals


def evaluate() -> dict[str, Any]:
    with session_factory()() as db:
        awcs = list(db.scalars(select(AWC.id)))
        centres = service.load(db, awcs)
    now = get_clock().now()
    high = {c.awc: [f.code for f in signals.centre_flags(c, now) if f.severity == "high"] for c in centres}
    flagged = {a for a, codes in high.items() if codes}
    planted = set(service.PLANTED)
    hit = flagged & planted
    return {
        "synthetic": True,
        "note": "Detection of patterns planted in synthetic data; says nothing about real-world accuracy.",
        "centres": len(centres),
        "planted": service.PLANTED,
        "flagged_high": {a: high[a] for a in sorted(flagged)},
        "precision": round(len(hit) / len(flagged), 3) if flagged else None,
        "recall": round(len(hit) / len(planted), 3),
    }


def main() -> None:
    from poshan.core.seed import ensure_seeded

    ensure_seeded()
    out = evaluate()
    path = get_settings().artifacts_dir / "evidence" / "integrity.json"
    path.write_text(json.dumps(out, indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps(out, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
