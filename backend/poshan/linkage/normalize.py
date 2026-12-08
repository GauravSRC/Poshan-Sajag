"""Normalise raw identity records from each source into comparable fields for linkage."""

from __future__ import annotations

import re
from datetime import date
from typing import Any

from poshan.linkage.phonetic_hi import hindi_phonetic_key, split_name

_ISO = re.compile(r"^(\d{4})-(\d{2})-(\d{2})$")
_DMY = re.compile(r"^(\d{1,2})[/-](\d{1,2})[/-](\d{4})$")
_YEAR = re.compile(r"^(\d{4})$")

SEX_MAP = {"m": "M", "male": "M", "boy": "M", "पुरुष": "M", "बालक": "M", "लड़का": "M",
           "f": "F", "female": "F", "girl": "F", "स्त्री": "F", "महिला": "F", "बालिका": "F", "लड़की": "F"}


def parse_dob(raw: Any) -> tuple[str | None, int | None]:
    """Return (ISO date or None, year or None). Day-month order is taken as written (dd-mm-yyyy)."""
    if raw is None:
        return None, None
    s = str(raw).strip()
    if not s or s.lower() in {"nan", "none", "nat"}:
        return None, None
    if m := _ISO.match(s[:10]):
        y, mo, d = map(int, m.groups())
    elif m := _DMY.match(s):
        d, mo, y = map(int, m.groups())
    elif m := _YEAR.match(s):
        return None, int(m.group(1))
    else:
        return None, None
    try:
        return date(y, mo, d).isoformat(), y
    except ValueError:
        # e.g. a swapped day-month that is not a valid date: keep the year only
        return None, y


def parse_sex(raw: Any) -> str | None:
    if raw is None:
        return None
    return SEX_MAP.get(str(raw).strip().lower())


def parse_awc(raw: Any, village: Any = None, village_to_awc: dict[str, str] | None = None) -> str | None:
    """Return a two-digit centre number ("07") from any code style, or from the village name."""
    if raw is not None and str(raw).strip() and str(raw).lower() != "nan":
        digits = re.findall(r"(\d{1,2})(?!.*\d)", str(raw))
        if digits:
            return f"{int(digits[-1]):02d}"
    if village is not None and village_to_awc:
        return village_to_awc.get(str(village).strip().lower())
    return None


def _clean(v: Any) -> str | None:
    if v is None:
        return None
    s = str(v).strip()
    return None if not s or s.lower() in {"nan", "none"} else s


def normalize_record(rec: dict[str, Any], village_to_awc: dict[str, str]) -> dict[str, Any]:
    given = split_name(_clean(rec.get("given_raw")))
    mother = split_name(_clean(rec.get("mother_raw")))
    father = split_name(_clean(rec.get("father_raw")))
    mother_given = mother["given"] or given["baby_of"]
    dob, year = parse_dob(rec.get("dob_raw"))
    return {
        "unique_id": rec["src_id"],
        "source": rec["source"],
        "given_norm": given["given"],
        "given_phon": hindi_phonetic_key(given["given"]) if given["given"] else None,
        "given_init": (hindi_phonetic_key(given["given"]) or "")[:1] or None if given["given"] else None,
        "surname": given["surname"] or father["surname"] or mother["surname"],
        "mother_norm": mother_given,
        "mother_phon": hindi_phonetic_key(mother_given) if mother_given else None,
        "father_norm": father["given"],
        "father_phon": hindi_phonetic_key(father["given"]) if father["given"] else None,
        "dob": dob,
        "dob_year": year,
        "sex": parse_sex(rec.get("sex_raw")),
        "awc": parse_awc(rec.get("awc_raw"), rec.get("village_raw"), village_to_awc),
        "phone_hash": _clean(rec.get("phone_hash")),
        "baby_of": given["baby_of"] is not None,
    }
