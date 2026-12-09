# पोषण सजग · Poshan Sajag

**A co-pilot for Anganwadi workers: it spots children at rising risk of malnutrition and hands the worker one
clear follow-up each day, in Hindi, online or offline.**

> **All child data here is synthetic.** Results validate the method, not field performance. This is a prototype,
> not clinical guidance.

## Live demo

| | Link |
|---|---|
| Web app | <https://poshan-sajag.vercel.app> |
| API reference | <https://poshan-sajag-api.onrender.com/docs> |

**PIN for every demo login: `1234`**

| Role | Login | Sees |
|---|---|---|
| Anganwadi worker | सुनीता (`aww-07`) | Today's list for AWC-07 |
| Supervisor, Sector 3 | मीना (`sup-sec3`) | AWC-07's sector |
| Supervisor, Sector 4 | फ़रीदा (`sup-sec4`) | AWC-12 and AWC-15 |
| CDPO | अंजलि वर्मा (`cdpo`) | The whole block |
| ANM | शबनम (`anm-sec4`) | Hand-offs |
| Demo admin | निर्णायक / एडमिन (`admin`) | Switches, audit, reset |

**Before presenting:** after a restart or redeploy, the first load of each officer dashboard is slow. On
9 Dec 2026 the block dashboard took about 150 s cold and under 2 s afterwards. Open the मीना, फ़रीदा and CDPO
dashboards once beforehand.

## 60-second walkthrough

| # | Do | What it shows |
|---|---|---|
| 1 | सुनीता → **प्रिया** | Severe (SAM) by WHO rules, not by AI: refer to NRC today; the ANM already has the hand-off |
| 2 | Back → **आरव** → **क्यों?** | Still "normal" today, but weight flat, ration missed, sibling history |
| 3 | On Aarav, **🎙 बोलकर पूछें** | Spoken question, editable transcript, answer read aloud (typing works too) |
| 4 | Open `/child/PS-07-0005/measure` (Kabir), type or say "कबीर का वज़न सात किलो दो सौ ग्राम" | Re-weigh prompt for an implausible drop; then enter 8.5 |
| 5 | Repeat a measurement in airplane mode, then reconnect | Saved on the phone, synced later |
| 6 | फ़रीदा → **Escalations**, then `/sector/integrity` | Overdue referral; ration and rounding signals for AWC-12 |
| 7 | Admin → `/responsible-ai` → switch **Speech-to-text down**, then use the microphone as सुनीता | The fallback takes over; switch it back off |
| 8 | `/evidence`, `/impact`, `/responsible-ai` | Measured results, assumptions and the fairness gap |

A longer script is in [DEMO_SCRIPT](docs/DEMO_SCRIPT.md).

## What works, and what is partial

| Feature | State |
|---|---|
| WHO safety rules, data-quality guard, one action per child, follow-ups and escalation | Works |
| 60-day risk forecast with reasons | Works on synthetic data; fairness target **not met** |
| Hindi app, offline measurement and sync | Works |
| Voice input and spoken answers | Sarvam on the demo, else the phone's own speech engine, else typing. Not tested with real workers or noise |
| Gnani voice | Built and tested with mocks; **never run live** (no key) |
| Bhashini voice | Built; not run (no credentials) |
| Questions and answers | Grounded, with template **fallback**; the external model can fail or run out of quota |
| Supervisor, CDPO and ANM screens | Work; slow on first load (see above) |
| Integrity signals and spot checks | **Partial**: rules over synthetic records, uncalibrated |
| Tamper-evident audit log, access history | **Partial**: no external anchor |
| Sign-in | **Demo only**: shared PIN |
| Child-360 record linkage | Works offline on assumed source schemas |

## Results (synthetic data)

Backtest of 151 onsets, top-5 list per centre per week ([IMPACT](docs/IMPACT.md)):

| | Flagged before onset | ≥30 days early | Median lead |
|---|---|---|---|
| Today's practice (assumed) | 0% | 0% | 0 days |
| Growth-only list | 67.5% | 38.4% | 26 days |
| Poshan Sajag | 76.8% | 41.7% | 28 days |

The gain over a growth-only list at ≥30 days is modest (95% interval −2.1 to +8.8 points). The fairness target
of a ≤5-point recall gap is **not met** (sex 10.5, social group 12.1 points); see the
[model card](docs/MODEL_CARD.md).

## Architecture

![Architecture](docs/screenshots/09-architecture.png)

## Screenshots

| Today's list | Why this child | Offline re-weigh prompt |
|---|---|---|
| ![today](docs/screenshots/01-today.png) | ![why](docs/screenshots/02-child-why.png) | ![reweigh](docs/screenshots/03-offline-reweigh.png) |

## Tech stack

FastAPI, SQLAlchemy (SQLite or Postgres), LightGBM, Splink (offline only); React, Vite, Dexie, Workbox,
Leaflet; pytest, Vitest, Playwright.

## Run locally

Needs Python 3.12 and Node 20+.

```powershell
./scripts/dev.ps1      # Windows
./scripts/dev.sh       # macOS / Linux (not yet tried)
```

Open <http://localhost:5173>. **No API keys are needed:** voice falls back to the phone's speech engine or
typing, and the assistant answers from fixed templates.

Tests: `cd backend && pytest` · `cd frontend && npm test` · `npm run e2e`.
Rebuild all artifacts: `python -m poshan.pipeline.build_all` (needs `requirements-pipeline.txt`).

## Environment variables

Names only; defaults and notes are in [backend/.env.example](backend/.env.example). Never commit values.

| Group | Names |
|---|---|
| Mode | `APP_ENV`, `DEMO_MODE`, `DEMO_TODAY`, `ALLOW_EXTERNAL_LLM`, `AI_RANKING`, `LLM_ASSISTANT` |
| Security | `JWT_SECRET`, `IDENTITY_ENC_KEY`, `ALLOWED_ORIGINS`, `RATE_LIMIT_PER_MINUTE` |
| Database | `DATABASE_URL`, `DB_POOL_SIZE`, `DB_DISABLE_PREPARED`, `DB_CONNECT_TIMEOUT_S`, `DB_STATEMENT_TIMEOUT_MS`, `DB_LOCK_TIMEOUT_MS` |
| LLM | `LLM_PROVIDER`, `ANTHROPIC_API_KEY`, `ANTHROPIC_MODEL`, `OPENAI_COMPAT_BASE_URL`, `OPENAI_COMPAT_API_KEY`, `OPENAI_COMPAT_MODEL` |
| Voice | `VOICE_PROVIDER_ORDER`, `GNANI_API_KEY`, `GNANI_STT_MODEL`, `GNANI_TTS_MODEL`, `GNANI_TTS_VOICE`, `SARVAM_API_KEY`, `SARVAM_STT_MODEL`, `SARVAM_TTS_MODEL`, `SARVAM_TTS_SPEAKER`, `BHASHINI_USER_ID`, `BHASHINI_ULCA_API_KEY`, `BHASHINI_PIPELINE_ID` |
| Providers | `PROVIDER_HOST_ALLOWLIST`, `PROVIDER_DAILY_BUDGET_INR` |
| Web app | `VITE_API_BASE_URL` |

## Deployment

- **Demo (synthetic data only):** web on Vercel, API on Render (Starter plan, Oregon region) with SQLite, which
  is reseeded after a restart. Steps: [DEPLOY](docs/DEPLOY.md).
- **Postgres / Neon:** supported by configuration, **not yet tested** against a server.
- **Production:** must be hosted in India and needs work that is not done: [DEPLOY_GOV](docs/DEPLOY_GOV.md).

## Privacy and responsible AI

WHO safety rules run before the model · the model never gates a ration, meal or referral · it abstains on thin or
stale data · live kill switches · identity encrypted at rest and removed before any LLM call · recorded speech
goes to the speech provider and may include a child's name · every child read and write is audited · integrity
signals are reasons to check, not accusations. Details: [DPDP](docs/DPDP.md) (for legal review) and the
`/responsible-ai` page.

## Known limitations

Synthetic data and assumed source schemas · no real sign-in · clinical text not reviewed by a clinician · Gnani
and Postgres untested · load tested only on one laptop
([results](docs/evidence/loadtest.json)) · slow first dashboard load. Full list:
[KNOWN_LIMITATIONS](docs/KNOWN_LIMITATIONS.md); not built: [ROADMAP](docs/ROADMAP.md).

## Documents

[Architecture](docs/ARCHITECTURE.md) · [Data](docs/DATA.md) · [Model card](docs/MODEL_CARD.md) ·
[Impact](docs/IMPACT.md) · [Costs](docs/COSTS.md) (assumed unit prices) · [Integration](docs/INTEGRATION.md) ·
[Providers](docs/INTEGRATIONS.md) · [Integrity](docs/INTEGRITY.md) · [DPDP](docs/DPDP.md) ·
[Deploy](docs/DEPLOY.md) · [Government deployment](docs/DEPLOY_GOV.md) · [Demo script](docs/DEMO_SCRIPT.md) ·
[Judge Q&A](docs/JUDGE_QA.md)

## Repository layout

```
backend/    FastAPI app, pipeline, tests, committed artifacts
frontend/   PWA and dashboards, unit and end-to-end tests
docs/       model card, data, impact, privacy, deploy, demo
scripts/    one-command run, pipeline, load test, smoke test
```

## Licence

MIT, see [LICENSE](LICENSE).
