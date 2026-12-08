# Data statement

> **All child-level data in this repository is synthetic.** No real child, family, worker or centre
> is represented. Names are drawn from common given-name lists; villages, the block "Sajagpur" and
> every identifier are fictional. Metrics computed on this data validate the *pipeline*; they are
> not evidence of real-world performance.

## What is simulated

A fictional block, **Sajagpur** (Varanasi district, Uttar Pradesh), with 20 Anganwadi centres
(`AWC-01` … `AWC-20`) in two sectors, about 60 enrolled children (0–72 months) per centre, and
records from **1 Nov 2025 to `DEMO_TODAY` (default 8 Dec 2026)**, so the Jul–Sep 2026 monsoon sits
inside the history. Generator: [`backend/poshan/synth/`](../backend/poshan/synth/), seed `2026`,
fully deterministic. Configuration: [`config.yaml`](../backend/poshan/synth/config.yaml).

### Growth model
- **Length/height** follows the WHO median plus a child-level HAZ offset (tuned for ≈30% stunting)
  and a slow random walk.
- **Weight** is derived from a latent weight-for-height z (WHZ) with the exact inverse of the WHO
  LMS formula used by the `anthro` package (`W = M·(1+L·S·z)^(1/L)`, with the SD23 extension
  beyond ±3 SD), so every generated reading round-trips to its intended z-score.
- **Latent WHZ** = child mean (vulnerability) + age effect + mean-reverting AR(1) + shocks:
  - illness episodes (diarrhoea / ARI) with a seasonal hazard peaking Jul–Sep, each −0.3 to −0.8 z
    in total, **building up over the 3 weeks after onset**;
  - missed take-home ration (6–36 months) adds a downward drift of −0.06 z/week for **8 weeks**;
    misses are persistent (a household that missed once is more likely to miss again);
  - lean-season drift (−0.035 z/week, Jun–Sep) for food-insecure households;
  - shocks recover slowly: 10% of the accumulated deficit per week (half-life ≈ 6.6 weeks);
  - household vulnerability: food insecurity, sibling SAM history, seasonal migration, low birth weight.

**These mechanisms and their sizes are assumptions of the simulation, not measured effects.** The
forecaster's ability to use missed rations or illness reports ahead of the next weighing exists on
this data because these mechanisms were simulated; whether they hold, and how strongly, must be
measured on real data in a pilot (see [MODEL_CARD.md](MODEL_CARD.md)).

### Measurements
- Monthly growth monitoring on a fixed day per centre; ~9% of visits missed (more when ill or away).
- Weight noise SD 0.1 kg (rounded to 0.1); length noise SD 0.7 cm; MUAC for ~35% of visits (6–59 m).
- **AWC-12 heaps** weights onto .0/.5 (62% of readings rounded to the half-kilo).
- **1.5% gross errors**: unit slips (7.2 → 72), digit swaps (8.4 → 4.8) and implausible drops;
  85% are followed by a re-measure within two days.
- Sambhav-style fortnightly home re-weighs for children found MAM/SAM.

### Programme signals
| Source (simulated export) | Content |
|---|---|
| Poshan Tracker | enrolment identity + growth monitoring |
| FRS | take-home ration pick-ups (6–36 m), daily hot-cooked-meal attendance (3–6 y) |
| eKavach | ASHA illness reports (~60% of true episodes reported), birth weight, sibling SAM treatment history |
| U-WIN | immunisation doses with due and given dates |
| UP Family ID | household size, members, migration flag, phone |

A synthetic **social group** attribute (A/B/C) exists only for the fairness audit and is never a
model input. Sex is likewise excluded from model inputs.

### Messy multi-source identities
Each child appears in 3–6 sources with independent spellings (Aarav / Arav / Aaruv), Devanagari
names in eKavach (आरव), mother's name in Poshan Tracker vs father's name in eKavach, honorifics in
Family ID ("Kumar", "Kumari", "Devi"), mixed date formats with day–month swaps and year-only dates,
centre-code variants (`AWC-07`, `07`, `VNS/SJP/AWC07`, `AWC 7`, village name only), hashed phone
numbers, missing fields, "Baby of <mother>" infant registrations and ~1.5% within-source
duplicates. A hidden `truth_child_id` is kept **only** to evaluate linkage.

Columns prefixed `truth_` or `audit_` are hidden ground truth or audit-only attributes. No model,
rule or runtime path reads them.

## Achieved calibration (last 31 days, children 0–59 months)

Values from [`artifacts/data/summary.json`](../backend/artifacts/data/summary.json):

| Indicator | Synthetic block | Target band |
|---|---|---|
| Wasting (WHZ < −2) | **19.1%** | 15–20% |
| Severe wasting (WHZ < −3) | **4.6%** | 3–5% |
| Stunting (HAZ < −2) | **30.5%** | ≈30% |
| Children enrolled at `DEMO_TODAY` | 1,257 | ≈1,200 |
| Growth measurements | 16,453 | — |

The target bands were chosen to sit near published Uttar Pradesh figures: NFHS-6 (2023–24) reports
19.2% of UP children under five as wasted and 31.5% as stunted (NFHS-6 State Fact Sheet, Uttar
Pradesh, MoHFW/IIPS). The synthetic block is not a model of any real block.

## Data-quality guard on the synthetic block

From [`artifacts/evidence/dq.json`](../backend/artifacts/evidence/dq.json):
- The guard flags **91.3%** of the 206 injected gross errors (unit slips 76/78, implausible drops
  95/108, digit swaps 17/20); 13 of the 18 misses are implausible drops.
- 13 of 16,247 clean readings (0.08%) were blocked. A block only asks for a re-weigh; it never
  withholds a service.
- Centre data-quality score (last 90 days): AWC-07 98%; AWC-12 70% with the heaping flag
  (74.2% of weights end in .0/.5 vs ≈20% expected).
- A weight *gain* is judged net of the WHO-expected gain for the child's age and interval
  (flag when the excess is above 12% of the previous weight). An earlier flat 15% rule flagged
  normal growth in young infants (e.g. 4.4 → 5.3 kg in the second month).

## Scripted demo cases (all fictional)

| Child | Centre | Situation at `DEMO_TODAY` |
|---|---|---|
| प्रिया Priya, F, 2 y | AWC-07 | WHZ −3.27, MUAC 112 mm (SAM); appetite test failed today |
| आरव Aarav, M, 13 m | AWC-07 | 8.0 kg for 3 months, WHZ −1.57; THR missed in the last 2 cycles; elder sister treated for SAM in 2024 |
| सना Sana, F, 11 m | AWC-07 | WHZ falling −0.7 → −1.2 over three months; diarrhoea reported by ASHA last week, after her last weighing |
| अनन्या Ananya, F, 4 y | AWC-07 | Absent from hot-cooked meals for the last 8 working days |
| कबीर Kabir, M, 9 m | AWC-07 | 8.4 kg last month; the demo logs 7.2 kg (re-weigh prompt), then 8.5 kg |
| दीपक Deepak, M, 18 m | AWC-15 | SAM, appetite test failed; NRC referral pending 52 h (escalated) |

The demo centre AWC-07 is curated so that these scripted children are its only acute cases and
lead its rising list (one unscripted child, PS-07-0024, is also rising, at lower risk): for its other children the latent WHZ recovers to at least −1.0 over the 90 days before the
last 120 days and stays there, recent readings use low measurement noise (calibrated equipment), and
infants are not stunted enough to trip the under-6-month flag. This keeps the demo list stable; it
is documented here because it makes AWC-07 healthier than the rest of the block.

## Reproduce

```
python -m poshan.pipeline.build_all      # from backend/, with requirements-pipeline.txt installed
```

## Child-360 linkage on the synthetic block

From [`artifacts/evidence/linkage.json`](../backend/artifacts/evidence/linkage.json) (Splink 4,
DuckDB; 6,642 source records from 5 systems):

| Metric | Value |
|---|---|
| Pairwise precision at the auto-link threshold (≥ 0.95) | **0.998** |
| Pairwise recall at the auto-link threshold | 0.985 |
| F1 after clustering | 0.995 |
| Cluster purity | 0.997 |
| Uncertain pairs sent to worker review (0.60–0.95) | 22 |

Linkage design notes: Devanagari names are transliterated (OPTITRANS-based) and reduced to a Hindi
phonetic key (vowel length, w/v, sh/s, schwa deletion), so Aarav, Arav and आरव share the key `arav`.
Mother's name, father's name and family phone are modelled as **one** household comparison: they
are shared by siblings, and treating them as independent evidence merged siblings in an early run.

## Forecaster training data

Weekly snapshots (Mondays) for every eligible child (6–59 months, not MAM/SAM, at least 2 valid
readings in 120 days), labelled with a validated MAM/SAM reading in the next 60 days. Splits:
out-of-time (train to 5 Jul 2026, validation to 16 Aug 2026, test to 9 Oct 2026, the last date
with a complete outcome window) and out-of-AWC (AWC-04, 09, 14, 19 never seen in training).
Results, baselines and limitations: [MODEL_CARD.md](MODEL_CARD.md).
