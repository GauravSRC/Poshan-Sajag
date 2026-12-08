# Running cost per Anganwadi centre

> **Unit prices are placeholders, not fetched from any provider. Verify before quoting.**

Defaults in [`backend/poshan/impact/costs.py`](../backend/poshan/impact/costs.py); live at `/api/v1/costs/estimate`.

| Item | Usage assumption (25 working days) | Placeholder price | ₹ / centre / month |
|---|---|---|---|
| LLM assistant | 5 questions/day, 1,500 in + 300 out tokens | ₹0.10 / ₹0.50 per 1k | 37.5 |
| Speech to text | 60 s/day | ₹0.50 per minute | 12.5 |
| Text to speech | 600 characters/day | ₹1.50 per 1k | 22.5 |
| Hosting share | ₹60,000/month across 5,000 centres | – | 12.0 |
| Rules, linkage, forecaster | own compute | – | about 0 |
| **Total** | | | **84.5** |

With on-device voice and template answers, only the hosting share remains.

## Load and capacity
[`docs/evidence/loadtest.json`](evidence/loadtest.json): 200 simulated workers for 90 s against one uvicorn process on
SQLite, with the load generator on the same laptop: 1,851 requests, 0 failures, p50 260 ms, **p95 6.9 s**, 18 req/s,
peak memory 212 MB. The p95 is too slow for production and needs profiling on Postgres with several processes.

Capacity estimate for 1,89,373 centres: 60 requests per centre per day, concentrated in 3 hours with a ×2 peak, gives
about 2,100 req/s. At 50% utilisation of the observed 18 req/s that is 234 instances. The observed rate is set by the
simulated think time, not a saturation limit, so treat this as a loose upper figure.

Reproduce: start the API, then `python scripts/loadtest/run.py`.
