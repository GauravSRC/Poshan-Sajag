# पोषण सजग · Poshan Sajag

A co-pilot for Anganwadi workers. It links a child's scattered records, flags rising malnutrition risk early,
and hands the worker one clear follow-up action each day, in Hindi, online or offline.

**All child-level data in this repository is synthetic.** Results validate the method, not field performance.

## Live links

| | URL |
|---|---|
| Web app | _add after deploying_ |
| API (OpenAPI at `/docs`) | _add after deploying_ |

## Screenshots

| Today's list | Why this child | Offline re-weigh prompt |
|---|---|---|
| ![today](docs/screenshots/01-today.png) | ![why](docs/screenshots/02-child-why.png) | ![reweigh](docs/screenshots/03-offline-reweigh.png) |

| Supervisor | Evidence hub |
|---|---|
| ![supervisor](docs/screenshots/04-supervisor.png) | ![evidence](docs/screenshots/06-evidence.png) |

## Quick start

Needs Python 3.12 and Node 20+.

```powershell
./scripts/dev.ps1      # Windows
./scripts/dev.sh       # macOS / Linux
```

Open http://localhost:5173, pick a role, PIN `1234`. No API keys are needed: voice falls back to the
phone's speech engine and the assistant answers from fixed templates. Optional providers and their keys are
listed in [INTEGRATIONS](docs/INTEGRATIONS.md).

## How it maps to the six judging criteria

| Criterion | What to look at | Evidence |
|---|---|---|
| Problem understanding | Data-quality guard before any score; one action per child; works offline | [DATA](docs/DATA.md), `/evidence` |
| Innovation | Child-360 linkage with Hindi name handling; on-device checks; Hindi voice | `/evidence`, [ARCHITECTURE](docs/ARCHITECTURE.md) |
| Technical quality | Monotone, calibrated forecaster compared with two baselines | [MODEL_CARD](docs/MODEL_CARD.md) |
| Impact | Backtest and assumption-driven simulator | [IMPACT](docs/IMPACT.md), `/impact` |
| Scalability | Load test, cost model, source adapters | [COSTS](docs/COSTS.md), [INTEGRATION](docs/INTEGRATION.md), [load test](docs/evidence/loadtest.json) |
| Responsible AI | Rules before AI, kill switch, fairness audit, audit log | `/responsible-ai`, [DPDP](docs/DPDP.md) |

Headline results on synthetic data (151 onsets, top-5 list per centre per week):

| | Flagged before onset | ≥30 days early | Median lead |
|---|---|---|---|
| Today's practice | 0% | 0% | 0 days |
| Growth-only list | 67.5% | 38.4% | 26 days |
| Poshan Sajag | 76.8% | 41.7% | 28 days |

The gain over a growth-only list at ≥30 days is modest (95% interval −2.1 to +8.8 points). The fairness
target of a ≤5-point recall gap is **not met** (sex 10.5, social group 12.1 points); see the model card.

## Architecture

```mermaid
flowchart LR
  S[Poshan Tracker · FRS · eKavach · U-WIN · Family ID] --> L[Child-360 linkage]
  L --> F[Features + calibrated forecaster]
  F --> A[API: safety rules, data-quality guard, action engine]
  A <--> W[Worker PWA: offline, Hindi voice]
  A --> D[Supervisor and CDPO dashboards]
  A -.optional.-> P[Speech and LLM providers]
```

## Tech stack

FastAPI, SQLAlchemy (SQLite or Postgres), LightGBM, Splink (offline only), React, Vite, Dexie, Workbox,
Leaflet, Playwright.

## Data statement

Synthetic block of 20 centres and 1,440 children, generated deterministically ([DATA](docs/DATA.md)).
Source schemas are assumed, pending official data dictionaries.

## Responsible AI in short

WHO 2023 safety rules run before the model · the model never gates a ration, meal or referral · it abstains on
thin or stale data · live kill switches · identity encrypted and removed before any LLM call · every child read
and write audited in a tamper-evident log · [integrity signals](docs/INTEGRITY.md) for supervisors.

What does not work yet: [known limitations](docs/KNOWN_LIMITATIONS.md) and [roadmap](docs/ROADMAP.md).

## Repository layout

```
backend/    FastAPI app, pipeline, tests, committed artifacts
frontend/   PWA and dashboards, unit and end-to-end tests
docs/       model card, data, impact, privacy, deploy, demo
scripts/    one-command run, pipeline, load test, smoke test
```

Tests: `cd backend && pytest` · `cd frontend && npm test` · `npm run e2e`.
Rebuild all artifacts: `python -m poshan.pipeline.build_all` (needs `requirements-pipeline.txt`).

## Licence

MIT, see [LICENSE](LICENSE).
