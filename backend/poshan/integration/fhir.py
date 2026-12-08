"""FHIR R4 export sketch: growth readings as Observation resources (ABDM-friendly).

Codes are LOINC candidates and must be verified against the ABDM / NRCeS profiles before any exchange.
No names or phone numbers are included.
"""

from __future__ import annotations

from typing import Any

CODES = {
    "weight_kg": ("29463-7", "Body weight", "kg", "kg"),
    "height_cm": ("8302-2", "Body height", "cm", "cm"),
    "muac_mm": ("56072-2", "Mid-upper arm circumference", "mm", "mm"),
}


def bundle(child_id: str, readings: list[dict[str, Any]]) -> dict[str, Any]:
    entries = []
    for r in readings:
        for field, (code, display, unit, ucum) in CODES.items():
            if r.get(field) is None:
                continue
            entries.append({"resource": {
                "resourceType": "Observation", "status": "final",
                "category": [{"coding": [{"system": "http://terminology.hl7.org/CodeSystem/observation-category",
                                          "code": "vital-signs"}]}],
                "code": {"coding": [{"system": "http://loinc.org", "code": code, "display": display}]},
                "subject": {"reference": f"Patient/{child_id}"},
                "effectiveDateTime": r["date"],
                "valueQuantity": {"value": r[field], "unit": unit, "system": "http://unitsofmeasure.org", "code": ucum},
            }})
    return {"resourceType": "Bundle", "type": "collection",
            "meta": {"tag": [{"display": "synthetic demo data; codes to be verified"}]}, "entry": entries}
