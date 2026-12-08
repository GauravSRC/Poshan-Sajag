"""CSV -> validation report -> idempotent upsert into the import staging table.

Rows are staged, never applied to child records directly: a staged row joins a child only through the
linkage step, so a bad file cannot change anyone's tier or actions.
"""

from __future__ import annotations

import csv
import io
import json
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from poshan.core.models import ImportRow
from poshan.integration import schemas as S

MAX_ROWS = 5_000


@dataclass(frozen=True)
class Source:
    label: str
    model: type[BaseModel]
    key: tuple[str, ...]     # natural key: re-importing the same row updates it


SOURCES: dict[str, Source] = {
    "poshan_tracker": Source("Poshan Tracker growth export", S.PoshanTrackerGrowth, ("pt_id", "measured_on")),
    "frs": Source("FRS THR / hot-cooked-meal log", S.FrsDistribution, ("frs_id", "event_date", "kind")),
    "ekavach": Source("eKavach illness / referral", S.EkavachHealth, ("ekavach_id", "event_date", "kind", "code")),
    "uwin": Source("U-WIN immunisation", S.UwinImmunisation, ("uwin_id", "vaccine")),
    "family_id": Source("Family ID household", S.FamilyIdHousehold, ("fid_id",)),
}
STATUS = "assumed schema - pending official data dictionaries"


def describe() -> dict[str, Any]:
    return {"status": STATUS, "sources": [
        {"id": k, "label": v.label, "natural_key": list(v.key), "schema": v.model.model_json_schema()}
        for k, v in SOURCES.items()]}


def validate(source: str, text: str) -> tuple[list[tuple[str, dict[str, Any]]], dict[str, Any]]:
    src = SOURCES[source]
    reader = csv.DictReader(io.StringIO(text.lstrip("﻿")))
    good: dict[str, dict[str, Any]] = {}
    errors: list[dict[str, Any]] = []
    seen = duplicates = 0
    for line, raw in enumerate(reader, start=2):
        seen += 1
        if seen > MAX_ROWS:
            errors.append({"line": line, "field": "*", "error": f"file limit is {MAX_ROWS} rows"})
            break
        values = {k: v for k, v in raw.items() if k and v not in (None, "")}
        try:
            row = src.model.model_validate(values).model_dump(mode="json")
        except ValidationError as e:
            errors += [{"line": line, "field": ".".join(map(str, x["loc"])), "error": x["msg"]} for x in e.errors()]
            continue
        key = json.dumps([row[k] for k in src.key])
        duplicates += key in good
        good[key] = row
    rejected = len({e["line"] for e in errors})
    report = {"source": source, "label": src.label, "schema_status": STATUS, "rows": seen, "valid": len(good),
              "rejected_rows": rejected, "duplicates_in_file": duplicates, "errors": errors[:50]}
    return list(good.items()), report


def upsert(db: Session, source: str, rows: list[tuple[str, dict[str, Any]]], at: datetime) -> dict[str, int]:
    existing = {r.key: r for r in db.scalars(select(ImportRow).where(ImportRow.source == source))}
    inserted = updated = unchanged = 0
    for key, payload in rows:
        cur = existing.get(key)
        if cur is None:
            db.add(ImportRow(source=source, key=key, payload=payload, updated_at=at))
            inserted += 1
        elif cur.payload != payload:
            cur.payload, cur.updated_at = payload, at
            updated += 1
        else:
            unchanged += 1
    return {"inserted": inserted, "updated": updated, "unchanged": unchanged}
