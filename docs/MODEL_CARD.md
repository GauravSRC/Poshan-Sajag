# Model card — Poshan Sajag 60-day wasting-risk forecaster

Version `ps-risk-2026.12-1` · generated 2026-12-08 by `python -m poshan.risk.model_card` · **Synthetic demo data** — every number below validates the pipeline; none is real-world performance.

## Intended use
- Rank children aged 6-59 months who are not yet MAM/SAM by their chance of becoming MAM/SAM in the next 60 days, so an Anganwadi worker can visit the few children who most need a visit this week.
- Give the top reasons (from the model's own contributions) and route to one protocol action.

## Out of scope
- Not a diagnosis. SAM/MAM status always comes from WHO 2023 cut-offs (rules), never from the model.
- Never a gate: no ration, meal, referral or service may be withheld or delayed because of a score.
- Not for children under 6 months or over 59 months, or children already MAM/SAM.
- Not validated on real data; field use needs a supervised pilot first.

## Model
- LightGBM gradient-boosted trees, binary objective, monotone constraints (basic method); 110 trees
- Inputs (23): `whz`, `waz`, `haz`, `muacz`, `muac_mm`, `whz_slope_60`, `whz_slope_120`, `wt_velocity_ratio`, `months_flat`, `thr_missed_3`, `thr_missed_consecutive`, `hcm_attendance_4w`, `days_since_illness`, `illness_since_measure`, `lbw`, `vaccines_overdue`, `hh_size`, `sibling_sam`, `migration`, `monsoon`, `age_months`, `dq_issues_120d`, `days_since_measure`
- Never inputs: `sex`, `social_group`, `month_sin`, `month_cos`
- Monotone (risk can never fall as these worsen): `whz` (↓), `waz` (↓), `muacz` (↓), `muac_mm` (↓), `whz_slope_60` (↓), `whz_slope_120` (↓), `wt_velocity_ratio` (↓), `months_flat` (↑), `thr_missed_3` (↑), `thr_missed_consecutive` (↑), `days_since_illness` (↓), `illness_since_measure` (↑), `lbw` (↑), `sibling_sam` (↑), `migration` (↑)
- Calibration: centred isotonic regression on the out-of-time validation window, stored as breakpoints
- Cut-offs: rising ≥ 0.154, watch ≥ 0.104, review band ±0.05

## Data
- Synthetic block of 20 Anganwadi centres (see docs/DATA.md); no real child data
- Label: first validated MAM/SAM reading within 60 days after the snapshot date
- Snapshots: heldout_train 3916, heldout_val 828, test 5754, train 16418, val 3519
- Out-of-time: train to 2026-07-05, validation to 2026-08-16, test to 2026-10-09; out-of-AWC: AWC-04, AWC-09, AWC-14, AWC-19

## Metrics (snapshot level)

| Set | Model | AUROC | AUPRC | Brier | ECE (15 bins) | Precision@5 per AWC-week | Recall at capacity |
|---|---|---|---|---|---|---|---|
| validation (calibration fit) | B2 | 0.882 | 0.529 | 0.074 | 0.023 | 0.45 | 0.53 |
| validation (calibration fit) | B1 | 0.867 | 0.503 | 0.077 | 0.012 | 0.41 | 0.49 |
| test: out-of-time, AWCs seen in training | B2 | 0.872 | 0.523 | 0.079 | 0.017 | 0.45 | 0.51 |
| test: out-of-time, AWCs seen in training | B1 | 0.867 | 0.520 | 0.081 | 0.020 | 0.46 | 0.51 |
| test: out-of-time, held-out AWCs | B2 | 0.919 | 0.523 | 0.063 | 0.070 | 0.40 | 0.67 |
| test: out-of-time, held-out AWCs | B1 | 0.898 | 0.492 | 0.071 | 0.072 | 0.32 | 0.54 |
| held-out AWCs, training period | B2 | 0.911 | 0.563 | 0.066 | 0.032 | 0.47 | 0.63 |
| held-out AWCs, training period | B1 | 0.910 | 0.586 | 0.065 | 0.031 | 0.46 | 0.62 |

B0 (today's status rule) flags none of these children: by definition it acts only once MAM/SAM is measured.

## Lead time (event level, top-5 list per AWC-week)

Onsets 2026-09-04 → 2026-12-08: 151 new MAM/SAM episodes (22 in held-out AWCs). 95% intervals resample AWCs.

| Baseline | Flagged before onset | Flagged ≥ 30 days early | Median lead (days) |
|---|---|---|---|
| B0 status rule (today) | 0.0% | 0.0% (0–0%) | 0 (0–0) |
| B1 growth-only | 67.5% | 38.4% (33–46%) | 26 (24–28) |
| B2 full model | 76.8% | 41.7% (36–48%) | 28 (26–29) |

B2 − B1, share flagged ≥ 30 days early: 95% interval -2.1 to 8.8 points.

Monotonicity check: 0 violations on 1,000 test snapshots.

## Fairness (test window, recall at the rising cut-off)

- **sex**: F 67.6%, M 78.1%; gap 10.5 points (95% CI 0.8–24.7); target ≤ 5 points: not met.
  Gap of 10.5 points exceeds the 5-point target (95% CI 0.8-24.7 points; the interval is wide because cases are few). Children who went on to MAM/SAM started from mean WHZ -1.65 in group F vs -1.76 in group M. Share of those outcomes met by MUAC alone (fixed 125 mm cut-off): F 7%, M 1%. The attribute is not a model input. Next step: re-check the gap on real pilot data and review the cut-off with programme officers before changing anything.
- **social_group**: A 72.3%, B 66.0%, C 78.1%; gap 12.1 points (95% CI 3.2–33.5); target ≤ 5 points: not met.
  Gap of 12.1 points exceeds the 5-point target (95% CI 3.2-33.5 points; the interval is wide because cases are few). Children who went on to MAM/SAM started from mean WHZ -1.7 in group B vs -1.78 in group C. Share of those outcomes met by MUAC alone (fixed 125 mm cut-off): A 6%, B 1%, C 0%. The attribute is not a model input. Next step: re-check the gap on real pilot data and review the cut-off with programme officers before changing anything.
  Children without a linked Family ID record (no group recorded): recall 81.4%.

## Drift

PSI against the training window (last 4 weeks): `month_sin` 10.05 (investigate), `month_cos` 4.33 (investigate), `days_since_illness` 0.12 (watch), `months_flat` 0.05 (stable), `whz_slope_120` 0.05 (stable).
Non-seasonal inputs needing attention: `days_since_illness`.

## Backtest (top-5 list vs today)

- onsets flagged before onset: 77% vs 0% today
- onsets flagged 30 days early: 42% vs 0% today
- median lead days: 28 days vs 0 today
- extra visits per awc week: 5.0

## Safety
- Safety rules (WHO 2023 SAM/MAM, oedema, under-6-month flag) run first and are never overridden.
- Abstains with 'डेटा कम — दोबारा मापें' when there are fewer than 2 valid readings in 120 days or the newest reading failed the data-quality guard.
- Flags for supervisor review when the probability is within ±0.05 of the rising cut-off and the contributions pull in opposite directions.
- AI ranking can be switched off live (AI_RANKING=false); the list then falls back to rules and overdue items.

## Limitations
- All metrics are measured on synthetic data simulated from assumed mechanisms (missed rations, illness, lean season, migration); they validate the pipeline, not real-world performance.
- On this data the full model's lead-time gain over a growth-only model is modest and its 95% interval (-2.1 to 8.8 points) includes zero; whether non-growth signals add lift must be measured on real data.
- Held-out centres are less well calibrated (ECE 0.070 vs 0.023 on validation); calibration should be refitted per district in a pilot.
- Recall gaps exceed the 5-point target for: sex, social_group (see Fairness); the intervals are wide because cases are few.
- Feature definitions assume monthly growth monitoring and timely data entry in source systems.

## Monitoring plan
- Weekly: PSI per feature against the training window (Responsible-AI centre).
- Monthly, once outcomes are known: calibration (ECE) and recall at the rising cut-off overall and by sex, social group and AWC.
- Retrain when non-seasonal drift persists for 4 weeks or ECE on new labelled weeks exceeds 0.05.
