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
  - illness episodes (diarrhoea / ARI) with a seasonal hazard peaking Jul–Sep, each −0.3 to −0.8 z,
    decaying 18%/week (partial recovery over 4–8 weeks);
  - missed take-home ration (6–36 months) adds a downward drift for 4 weeks; misses are persistent
    (a household that missed once is more likely to miss again);
  - household vulnerability: food insecurity, sibling SAM history, seasonal migration, low birth weight.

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
| Wasting (WHZ < −2) | **19.5%** | 15–20% |
| Severe wasting (WHZ < −3) | **3.5%** | 3–5% |
| Stunting (HAZ < −2) | **29.3%** | ≈30% |
| Children enrolled at `DEMO_TODAY` | 1,257 | ≈1,200 |
| Growth measurements | 16,568 | — |

The target bands were chosen to sit near published Uttar Pradesh figures: NFHS-6 (2023–24) reports
19.2% of UP children under five as wasted and 31.5% as stunted (NFHS-6 State Fact Sheet, Uttar
Pradesh, MoHFW/IIPS). The synthetic block is not a model of any real block.

## Data-quality guard on the synthetic block

From [`artifacts/evidence/dq.json`](../backend/artifacts/evidence/dq.json):
- The guard flags **95.4%** of the 217 injected gross errors (unit slips 67/67, implausible drops
  122/129, digit swaps 18/21).
- 3 of 16,351 clean readings (0.02%) were blocked.
- Centre data-quality score (last 90 days): AWC-07 96%; AWC-12 71% with the heaping flag
  (69.8% of weights end in .0/.5 vs ≈20% expected).

## Scripted demo cases (all fictional)

| Child | Centre | Situation at `DEMO_TODAY` |
|---|---|---|
| प्रिया Priya, F, 2 y | AWC-07 | WHZ −3.27, MUAC 112 mm (SAM); appetite test failed today |
| आरव Aarav, M, 13 m | AWC-07 | 8.0 kg for 3 months, WHZ −1.58; THR missed in the last 2 cycles; elder sister treated for SAM in 2024 |
| सना Sana, F, 11 m | AWC-07 | Diarrhoea reported by ASHA last week; WHZ −0.71 → −1.76 |
| अनन्या Ananya, F, 4 y | AWC-07 | Absent from hot-cooked meals for the last 8 working days |
| कबीर Kabir, M, 9 m | AWC-07 | 8.4 kg last month; the demo logs 7.2 kg (re-weigh prompt), then 8.5 kg |
| दीपक Deepak, M, 18 m | AWC-15 | SAM, appetite test failed; NRC referral pending 52 h (escalated) |

The demo centre AWC-07 is curated so that these scripted children are its only acute cases.

## Reproduce

```
python -m poshan.pipeline.build_all      # from backend/, with requirements-pipeline.txt installed
```

## Child-360 linkage on the synthetic block

From [`artifacts/evidence/linkage.json`](../backend/artifacts/evidence/linkage.json) (Splink 4,
DuckDB; 6,677 source records from 5 systems):

| Metric | Value |
|---|---|
| Pairwise precision at the auto-link threshold (≥ 0.95) | **0.998** |
| Pairwise recall at the auto-link threshold | 0.984 |
| F1 after clustering | 0.993 |
| Cluster purity | 0.997 |
| Uncertain pairs sent to worker review (0.60–0.95) | 49, of which 40 are true matches |

Linkage design notes: Devanagari names are transliterated (OPTITRANS-based) and reduced to a Hindi
phonetic key (vowel length, w/v, sh/s, schwa deletion), so Aarav, Arav and आरव share the key `arav`.
Mother's name, father's name and family phone are modelled as **one** household comparison: they
are shared by siblings, and treating them as independent evidence merged siblings in an early run.
