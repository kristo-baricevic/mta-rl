**Historical timing estimate:** [The physical baseline](PHYSICAL_BASELINE.md) now includes track competition, turnbacks and storage. Use its results for current simulated service performance.

# First timetable-following baseline

## Active inputs

- **Base:** crossover speed 10 mph (4.4704 m/s).
- **Comparison:** crossover speed 15 mph (6.7056 m/s), hypothetical.
- **Both:** terminal preparation 120 seconds; the same 25 vehicles, timetable, geometry and train length.
- Storage tracks retain their separate 5 m/s assumption; the lower limit applies where restrictions overlap. Ordinary mainline sections retain the 20 m/s assumption.

Neither crossover setting is a verified local limit. The 10 mph choice follows the published general switch rule provisionally; local exceptions and CBTC terminal approaches remain unknown. Preparation remains an assumption. See `configs/l_speed_profiles.json` and [source review](EIGHTH_AV_SPEED_REVIEW.md).

The slower base preserves the 25-vehicle offline assignment, but exposes **2,201 failing terminal-variant checks**, previously 1,498. These count candidate paths against templates, not delayed trains. The largest mismatch is 28.53 seconds at 8 Av. Some Canarsie intervals are tight too; failures remain in the audit.

## What ran

This is an **analytical timing run, not a physical train simulator**. It computes travel, station waits and vehicle reuse without contention for occupied tracks or platforms.

The controller chooses among 25%, 50%, 75% and 100% of each section's limit. It selects the slowest option that can reach the next stop in time; otherwise the fastest. Intermediate stops allow at least 10 seconds. No train departs early. Early final arrival is allowed; it is not another departure or reward.

Each train keeps its duties. Its next departure waits for its previous actual arrival plus preparation and required empty-movement allowances. Preparation counts once. Empty movements and initial positioning use prescribed paths' calculated time allowances; **those movements are not physically executed**. Yard access and storage remain untested.

Both speeds use matching predetermined terminal-track assignments, keeping arrival and departure on the same track through reversal. Two runs per speed change which track is chosen first. This is not a platform-availability allocator.

We ran November 16's 24 hours after Sunday warm-up. Selection uses scheduled departure timestamps, including after-midnight Sunday-service trips in Monday's period. Each run has **554 requested departures**, 441 earlier warm-up/carry-in duties and all 25 vehicles. Already requested trips have two hours to finish after the horizon.

## Timing results

| Result | 10 mph | 15 mph |
|---|---:|---:|
| Requested trips | 554 | 554 |
| Finished by the end of the two-hour finish period | 554 | 554 |
| Mean final-arrival delay across two track sequences | 7.11–7.16 s | 2.46–2.48 s |
| Largest final-arrival delay | 28.53 s | 9.89 s |
| Trip-origin departures delayed over one second | 0 | 0 |

In this no-conflict calculation, gaps between assigned trips absorb the arrival delays before the next trip begins. This does not establish performance when other trains occupy the tracks. All requested trips remain counted; unfinished trips would be reported separately.

## Completion checks

- [x] Generate separate speed profiles without changing timetable or fleet.
- [x] Retain preparation and label operating assumptions.
- [x] Test slowing when time allows, no early departure and late vehicle reuse.
- [x] Run paired 24-hour timing calculations with per-trip/per-stop records.
- [ ] Execute positioning and turnbacks with physical train footprints.
- [ ] Prevent conflicting movements and blocked exits.
- [ ] Add terminal availability and storage admission.
- [ ] Check motion and braking at smaller time steps.
- [ ] Run the physical 24-hour baseline and measure queues and unfinished trips.

Stage 2 has started, not finished. `simulation_ready` remains false. No RL training or seven-/28-day physical experiment has run.

## Reproduction

`configs/l_speed_profiles.json` names both movement tables. Corresponding `data/l_terminal_interval_audit*.parquet` tables retain failures. `baseline_results/summary.json` contains four runs. Each run directory contains trips, stops, positioning allowances and input/code hashes.

```sh
rtk proxy outputs/mta_stage1/.venv/bin/python outputs/mta_stage1/scripts/finish_l_inputs.py
rtk proxy outputs/mta_stage1/.venv/bin/python outputs/mta_stage1/scripts/timetable_baseline.py
rtk proxy outputs/mta_stage1/.venv/bin/python -m pytest outputs/mta_stage1/tests -q
```

Implementation record: use the existing editable workspace; preserve the original archive. Scope ruling: begin controller/timing checks while leaving physical protection explicitly unfinished. No subagent or independent reviewer was used. Initial tests failed because the controller module did not exist. A subsequent test incorrectly treated final arrival as another departure; final-stop behavior is checked separately. Verification is recorded in `checks.json`.
