# Data-integrity signals

Simple rules over the records that give a supervisor a reason to look. A signal is **not** an accusation. Nothing
here edits a record, applies a penalty, or affects any child's ration, meal or referral.

Screens: supervisors and CDPOs at `/sector/integrity`; workers see their own centre at `/review` and can add an
explanation. Decisions and explanations are written to the audit log.

## Thresholds

Records from the last 200 days are used unless stated. Values are starting points chosen for the demo and have
not been calibrated on field data.

| Code | Raised when | Minimum data | Severity |
|---|---|---|---|
| `HEAPING` | ≥35% of weights end in .0 or .5 (about 20% expected) | 30 weights | review; high from 45% |
| `IDENTICAL` | ≥25% of consecutive weights for a child are exactly equal | 30 pairs | review |
| `BURST` | ≥10 readings entered within 5 minutes | 10 timed entries | high |
| `BACKDATED` | ≥30% entered more than 7 days after their date | 10 timed entries | high |
| `ODD_HOURS` | ≥30% entered before 06:00 or after 21:00 | 10 timed entries | review |
| `DQ_OVERRIDE` | ≥50% of quality warnings confirmed without re-weighing | 10 warnings | review |
| `SAM_CLEARED` | A same-date correction removes severe wasting | 1 case | high |
| `RATION` | Packets issued exceed stock received, or >20% issued without face verification | 1 month | high |
| `UNMEASURED` | ≥30% of children with no reading in 35 days | any | review |
| `REFERRAL_OPEN` | A referral unconfirmed for more than 7 days | 1 referral | review |

Entry-time signals judge only readings that carry a device entry time, and trust that time. A device with a wrong
clock can raise them.

## Spot checks

Each month every centre gets 5 children chosen by a fixed hash of the month and child ID, so nobody picks them
and everyone sees the same list. The supervisor records a re-measurement; a difference of up to 0.2 kg counts as
agreement.

## Evidence, and what it is worth

`python -m poshan.integrity.evaluate` writes `backend/artifacts/evidence/integrity.json`. Patterns are planted in
two synthetic centres (rounded weights with mismatched ration records; a late-night back-dated burst) and both are
found with no other centre raised at high severity. This shows the rules fire on what they were written for. It
says **nothing** about accuracy on real records.

The ration ledger is synthetic. No real stock or face-verification system is connected.

## Not built

Duplicate or non-existent child detection, a nightly job, flag history over time, and a view of how long flags
stay open.
