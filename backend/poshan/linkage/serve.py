"""Runtime access to linkage artifacts.

Hot path: plain JSON (source record -> golden child id). Splink, DuckDB and pandas are imported lazily
and only for admin new-record matching, which is kept out of the request hot path.
"""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Any

from poshan.core.config import get_settings

AUTO_LINK = 0.95
REVIEW_MIN = 0.60


def _dir() -> Path:
    return get_settings().artifacts_dir / "linkage"


@lru_cache(maxsize=1)
def clusters() -> dict[str, Any]:
    data: dict[str, Any] = json.loads((_dir() / "clusters.json").read_text(encoding="utf-8"))
    return data


def src_to_child() -> dict[str, str | None]:
    mapping: dict[str, str | None] = clusters()["src_to_child"]
    return mapping


@lru_cache(maxsize=1)
def review_pairs() -> list[dict[str, Any]]:
    pairs: list[dict[str, Any]] = json.loads((_dir() / "review_pairs.json").read_text(encoding="utf-8"))
    return pairs


def classify(probability: float) -> str:
    if probability >= AUTO_LINK:
        return "auto_link"
    if probability >= REVIEW_MIN:
        return "review"
    return "separate"


def pipeline_available() -> bool:
    try:
        import duckdb  # noqa: F401
        import pandas  # noqa: F401
        import splink  # noqa: F401
    except ImportError:
        return False
    return (_dir() / "model.json").exists() and (_dir() / "records.parquet").exists()


def match_new_records(raw_records: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Score incoming identity records against the linked population with the saved Splink model.

    Raises RuntimeError when pipeline dependencies are not installed on this instance.
    """
    if not pipeline_available():
        raise RuntimeError("linkage model or pipeline dependencies not available on this instance")
    import pandas as pd
    from splink import DuckDBAPI, Linker, block_on

    from poshan.linkage.normalize import normalize_record

    awcs = json.loads((get_settings().artifacts_dir / "data" / "awcs.json").read_text(encoding="utf-8"))
    village_to_awc = {a["village"].lower(): f"{a['num']:02d}" for a in awcs}
    existing = pd.read_parquet(_dir() / "records.parquet")
    new = pd.DataFrame([normalize_record(r, village_to_awc) for r in raw_records])
    linker = Linker(existing, str(_dir() / "model.json"), DuckDBAPI(), set_up_basic_logging=False)
    res = linker.inference.find_matches_to_new_records(
        new,
        blocking_rules=[block_on("awc", "given_init"), block_on("awc", "dob_year"), block_on("phone_hash")],
        match_weight_threshold=-2,
    ).as_pandas_dataframe()
    mapping = src_to_child()
    out: list[dict[str, Any]] = []
    for uid in new["unique_id"]:
        cand = res[res["unique_id_r"] == uid].sort_values("match_probability", ascending=False)
        best = cand.iloc[0] if len(cand) else None
        p = float(best["match_probability"]) if best is not None else 0.0
        out.append({
            "src_id": uid,
            "best_match_src_id": None if best is None else str(best["unique_id_l"]),
            "child_id": None if best is None else mapping.get(str(best["unique_id_l"])),
            "match_probability": round(p, 4),
            "decision": classify(p),
        })
    return out
