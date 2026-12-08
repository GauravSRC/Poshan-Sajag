# Impact: method and assumptions

All numbers come from synthetic data.

## Backtest
- **Today:** act only once a monthly reading shows MAM or SAM.
- **Poshan Sajag:** the same, plus a weekly top-5 risk list per centre (no repeat visit within 14 days).
- 151 onsets between 4 Sep and 8 Dec 2026, 20 centres; 95% intervals resample centres.

| | Today | Poshan Sajag (95% CI) |
|---|---|---|
| Flagged before onset | 0% | 76.8% (71.3–82.6) |
| Flagged ≥30 days early | 0% | 41.7% (35.8–48.0) |
| Median lead | 0 days | 28 days (26–29) |
| Share of list visits reaching a future case | – | 33% (about 3 visits per case) |

A growth-only list reaches 38.4% at ≥30 days, so most of the gain comes from ranking at all; the extra signals
add a modest amount (interval of the difference includes zero).

The backtest measures **how early** a child would be reached, not what the visit achieves.

## Simulator (`/impact`)
`averted per 1,000 children per year = I × r(k) × c × e`

| Symbol | Meaning | Default | Source |
|---|---|---|---|
| I | onset incidence | 609 | synthetic replay (151 onsets, 952 children, 95 post-monsoon days, annualised). High, and not a real-world figure |
| r(k) | share flagged ≥30 days early with k visits | 0.417 at k=5 | backtest |
| c | action completion | 0.8 | **assumption** |
| e | intervention effect | 0.20 (0–0.40) | **assumption, to be measured in a pilot** |

At the defaults this gives about 41 per 1,000 per year (band 35–47). The band reflects only the uncertainty in r.

**Rough illustration only:** applying that rate to 1,89,373 operational centres in UP (Lok Sabha USQ 2174) with about
63 children each gives about 4,85,000. It inherits the synthetic incidence and both assumptions; do not quote it as a forecast.

## Context
UP child wasting was 19.2% in NFHS-6 (2023–24), up from 17.3% in NFHS-5; stunting 31.5% against 39.7%
(NFHS fact sheets). Wasting recorded in Poshan Tracker was 5.04% in June 2025 (Lok Sabha USQ 2144).

## Measuring the real effect
Stepped-wedge pilot in about 40 centres over 6 months, aligned with the June–September Sambhav cycle. Centres
switch on in randomised order. Primary outcome: new MAM/SAM onsets per 1,000 child-months. Secondary: lead time,
follow-up completion, worker time per day, false-alarm rate, recall by sex and social group.
