# Finish L-only reliability checks before transfers

Authorized scope: random disruptions and mileage failures; continuous seven-day
operation; reliable save/resume; repeated training; multiple collectors and
compute measurements. Execute in the current checkout, without subagents or
changes to frozen reference inputs/results.

## Decisions

- Random infrastructure events initially close entry to a named track part.
  Trains already committed to a movement clear it; new conflicting movements
  wait. This is an entry restriction, not a track obstruction appearing under
  a moving train. Frequencies and repair durations are declared assumptions.
- Failure exposure is actual physical distance times cars per train. Each
  vehicle has independent reproducible distance and repair streams. A threshold
  crossing is applied at the end of the native motion step (at most one second),
  with overshoot recorded. No resampling at midnight or trip boundaries.
- The failure-enabled simulator makes empty movements interruptible too. This
  is opt-in; legacy/frozen atomic empty movements remain unchanged. A zero-rate
  comparison must be made within the same interruptible-motion mode.
- Generator-based train programs cannot be pickled safely. Start with a verified
  replay-based restart: reconstruct the environment from its recorded actions
  and inputs, then restore the learner exactly. Report replay cost; do not claim
  an instant simulator snapshot.
- Use fixed training budgets and distinct seeds; evaluation does not train.
  Multiple collectors send uniquely identified batches to one learner. Check
  quotas, duplicates, stale work, and worker failure explicitly.

## Work ledger

- [x] Random entry restrictions, mileage failures, overlap/recovery tests.
- [x] Seven-day baseline with one physical state and no midnight reset.
- [x] Action-journal restart with state/reward/next-update equivalence checks.
- [x] Equal-budget independent training runs and fixed evaluations.
- [x] Two/four collector tests and 1/2/4 worker runtime/memory measurements.
- [x] Final review, baseline verification, report and implementation-plan update.

2026-12-02: Started a seven-day nominal run from a read-only source snapshot;
the current data already contains the required calendar and finite fleet duties.
Self-review is used because the user explicitly requires single-agent work.

Verified: all 3,714 seven-day trips completed using the same 25 trains; all three
100,000-example training runs completed 554/554 scored trips; random-day tests
recovered from four mileage failures and three entry restrictions. Real L-line
restart reproduced state and subsequent learning, including a closure spanning
midnight and a two-worker restart. All 295 tests pass and a fresh 24-hour run
exactly reproduces the frozen reference. Self-review fixed duplicate disruption
manager replacement and prohibited checkpointing after a failed collector round.

The sequential 15-minute measurements finished: 1/2/4 collectors averaged
1,189/1,663/2,087 accepted examples per second and used 1.37/2.30/4.23 GB in summed
per-process peak memory. The predeclared rule selects four collectors for L-only
development. See the [report and graph](../runs/l_reliability/REPORT.md).
Remaining broader Stage 3 work includes fully asynchronous APEX, delayed incident
announcements, expanded-network measurements, and final study budgets. These
checks do not replace the final seven-/28-day learned-policy experiments.
