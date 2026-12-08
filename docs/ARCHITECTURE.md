# Architecture

```mermaid
flowchart TB
  subgraph Offline pipeline
    SY[Synthetic block] --> LK[Splink linkage] --> FT[Snapshot features] --> TR[LightGBM + isotonic] --> EV[Evidence JSON]
    TR --> JS[Model and rules exported for the phone]
  end
  subgraph API
    SEED[Idempotent seed] --> DB[(SQLite / Postgres)]
    DB --> ASSESS[Safety rules -> DQ state -> forecaster -> reasons]
    ASSESS --> ACT[Decision table -> one action, planner, follow-ups, escalation]
    ASK[Assistant: BM25 + guardrails]
  end
  subgraph Phone
    UI[React PWA] --> CHK[z-scores, DQ guard, safety rules on device]
    UI --> IDB[(Encrypted cache + outbox)]
  end
  EV --> SEED
  UI <-->|/api/v1, /sync| ASSESS
  UI --> ASK
```

| Concern | Choice | Why |
|---|---|---|
| Order of decisions | Safety rules, then data quality, then model | A model can never override a WHO threshold |
| Authority | Server for risk and actions; phone for instant checks | Offline use without divergent records |
| Offline | Service worker, Dexie cache, idempotent outbox with backoff | Patchy connectivity |
| Memory | No pandas, scikit-learn or Splink on the request path | Fits a 512 MB instance (measured peak 212–221 MB) |
| Providers | Speech and LLM are pluggable with fallbacks | Runs with no keys |

Code: `backend/poshan/{growth,dq,linkage,features,risk,actions,assistant,voice,api}`,
`frontend/src/{lib,features,components}`.

## Path to production

Pilot, then district, then state, as a module inside Poshan Tracker / eKavach through APIs; Bhashini as the default
voice in a government deployment; ABHA linkage; monthly outcome checks and retraining when drift or calibration
crosses the limits in the model card; Postgres and several API processes.

**Not done yet:** real data access and official schemas, field validation of Hindi speech recognition,
a production identity provider (the demo uses a shared PIN), scheduled retention and backups.
