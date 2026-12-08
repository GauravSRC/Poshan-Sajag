# Integration

> **Source schemas are assumed, pending official data dictionaries.**

| Source id | System | Natural key | Sample |
|---|---|---|---|
| `poshan_tracker` | growth export | pt_id, measured_on | [csv](../backend/poshan/integration/samples/poshan_tracker.csv) |
| `frs` | THR / hot-cooked-meal log | frs_id, event_date, kind | [csv](../backend/poshan/integration/samples/frs.csv) |
| `ekavach` | illness / referral | ekavach_id, event_date, kind, code | [csv](../backend/poshan/integration/samples/ekavach.csv) |
| `uwin` | immunisation | uwin_id, vaccine | [csv](../backend/poshan/integration/samples/uwin.csv) |
| `family_id` | household | fid_id | [csv](../backend/poshan/integration/samples/family_id.csv) |

- `GET /api/v1/integration/schemas` returns the JSON schemas.
- `POST /api/v1/integration/import/{source}?dry_run=true` (admin or CDPO, CSV body) returns a validation report.
  With `dry_run=false` valid rows are upserted into a staging table; re-importing changes nothing.
- Staged rows do **not** change child records. Joining them through linkage is the next build step.
- `GET /api/v1/children/{id}/fhir` returns growth readings as FHIR R4 `Observation` resources without names.
  The LOINC codes are candidates to verify against ABDM profiles.

FRS has been mandatory for THR distribution and 3–6 year hot-cooked-meal attendance since 1 July 2025 (MoWCD),
so a missed collection is a usable signal. It is never used to withhold anything.
