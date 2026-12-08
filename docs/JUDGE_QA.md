# Likely questions

1. **Do you have real data?** No. Everything is synthetic. Access needs a department agreement; our source schemas are assumptions.
2. **How will you validate?** Shadow mode on historical records, then a stepped-wedge pilot in about 40 centres over 6 months.
3. **How many false alarms?** On synthetic data about one in three list visits reaches a child who later becomes MAM/SAM. A visit is cheap and nothing is withheld.
4. **Does this add work?** It caps the day at the centre's capacity (default 5), gives one task per child, and takes input by voice.
5. **No network?** List, cards, measurement, quality checks and safety rules work offline; changes sync later without duplicates.
6. **Hindi speech accuracy?** Not measured in the field. We always read the number back and require confirmation, and a keypad is on the same screen.
7. **Privacy?** Identity is encrypted, access is scoped by role, every read is logged, and names are removed before any LLM call. DPDP mapping awaits legal review; breach and data-rights workflows are not built.
8. **Cost?** About ₹85 per centre per month with placeholder prices that need verification; far less without cloud AI.
9. **Can it scale?** The test shows zero errors at 200 simulated workers on one process, but p95 latency of 6.9 s, which must be fixed with Postgres and more processes before a pilot at scale.
10. **What if the model is wrong?** WHO rules run first and cannot be overridden. The model only ranks, abstains on thin data, and can be switched off live.
11. **Why not just Poshan Tracker?** It records. This links records across systems, checks them at entry, and turns them into a ranked action. It is designed to sit inside it, not replace it.
12. **Is the AI better than simple rules?** Slightly: 41.7% vs 38.4% flagged 30 days early compared with a growth-only list, and the interval includes zero. Ranking and action design matter as much as the model.
13. **Is it fair?** Not yet by our own target: recall gaps are 10.5 points by sex and 12.1 by social group, with wide intervals. We show this and would re-test on real data.
14. **Can the assistant give medical advice?** No. Dose, diagnosis and override questions are refused by fixed code before any model is called. Tested with mock models only, not a live one.
15. **Prior work?** Dimagi with AIF reported a 60-day forecast from 120 days of data with precision@4 of 0.32. Our synthetic results are not comparable to field numbers.
