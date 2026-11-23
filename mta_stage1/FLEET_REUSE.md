# Train assignments and actual storage — 22 November 2026

The revised assignment removes hours-long terminal waits between passenger trips in the checked runs. At 8 Av, assign the next departure to the oldest eligible arrival, instead of repeatedly choosing a more recently arrived train. At Canarsie, spare trains use the existing physical yard movements. All 22 long Canarsie breaks checked in each full-day run included stationary time in a numbered yard position.

The published timetable is unchanged. All 15,194 duties retain their dates, times, stops and routes: 446 warm-up duties and 14,748 duties over the following 28 service days. Only the assigned train changes. There are still exactly 25 trains, with unchanged initial positions and first trips. No train is created, removed or moved instantly between locations.

## What changed

The old rule preferred the most recently arrived eligible train at every terminal. This could repeatedly bypass an older train at 8 Av, leaving it waiting for hours. The replacement gives the oldest eligible arrival priority at 8 Av. Canarsie and Myrtle keep their previous assignment order; Canarsie has modeled yard storage, while indiscriminately changing Myrtle's order produced worse gaps in the assignment check.

Across the complete saved assignment, the longest scheduled 8 Av gap fell from 10 hours 36 minutes to 18 minutes. Gaps longer than 30 minutes fell from 96 to zero. These are schedule checks, not a 28-day physical simulation.

The physical storage paths did not require alteration for the checked day. The rebuilt assignment was run through those paths, including yard entry, parking, exit and return to passenger service. A new audit measures actual stationary time from executed train movements, rather than assuming a scheduled break means the train reached storage. Every long Canarsie break inspected passed that check. Thirty-five yard exits per run also passed the existing platform coordination and preparation-time checks.

## Full-day results

Each run includes the same Sunday warm-up, 554 requested trips in the scored day, and two hours to finish already requested trips. Figures below refer to final-stop arrivals; exact on-time counts are separate from one-minute and five-minute counts.

| Measure | Previous 10 mph | Revised 10 mph | Previous 15 mph | Revised 15 mph |
|---|---:|---:|---:|---:|
| Completed trips | 554 | 554 | 554 | 554 |
| No arrival lateness | 410 | 381 | 421 | 392 |
| Arrivals within one minute | 545 | 546 | 546 | 546 |
| Arrivals within five minutes | 554 | 554 | 554 | 554 |
| Mean arrival lateness | 9.01 s | 10.47 s | 4.25 s | 4.78 s |
| Worst arrival lateness | 157.71 s | 157.71 s | 133.58 s | 133.58 s |
| Mean first-departure lateness | 4.63 s | 4.01 s | 3.37 s | 3.11 s |
| Worst first-departure lateness | 118.53 s | 117.55 s | 110.50 s | 109.53 s |

This is a correction to how trains are assigned, not a claim that every punctuality measure improved. Changing assignments also changes which train uses each terminal platform and when its next movement occurs. Average final-arrival lateness increased by 1.47 seconds at 10 mph and 0.53 seconds at 15 mph. Exact on-time arrivals fell by 29 in each run. The longest delays did not increase; first-departure performance improved.

In both revised runs, the longest active platform wait was about 13 minutes 39 seconds at 8 Av and 14 minutes 3 seconds at Canarsie. No active platform wait exceeded 30 minutes. All 25 trains completed their programs and final parking, with no conflicting track occupancy, uncovered train-body samples or motion-limit errors found by the implemented checks.

**Run boundary:** four terminal holds longer than 30 minutes remain after a train's last assigned passenger trip in this finite experiment. These are end-of-run parking, not waits for a later departure. They are explicitly retained in the audit rather than counted as normal between-trip waits. A continuous multi-day run must retain subsequent duties instead of treating these end positions as a normal daily operating plan.

## Assumptions retained

- Train assignments are our research choices, not a verified MTA vehicle working timetable. The 25 trains are interchangeable; crew schedules, maintenance and vehicle-specific restrictions are not modeled.
- Assignments are computed before the run. At runtime, a train still must physically arrive, prepare and obtain a clear movement path before it can depart.
- The base crossover speed remains an assumed 10 mph, with 15 mph as a comparison. Terminal preparation remains 120 seconds. No speed, stopping-distance or occupancy rule was relaxed.
- Existing minimum assignment transitions remain: 120 seconds at the same terminal except 300 seconds at Myrtle; 240 seconds from Canarsie to East 105 St; 900 seconds from Myrtle to Canarsie or East 105 St. Physical simulation, not these minimums alone, determines actual departure time.
- Canarsie storage uses the existing 20 numbered yard positions and declared movement paths. Their operating permissions remain research assumptions. Long planned gaps use the existing storage rule when a slot is available; all 22 relevant breaks actually parked in these runs. Behavior with a full yard under other timetables or disruptions remains to be tested.

## Evidence and reproduction

The full suite passes 115 tests, including a regression test for repeated bypass at 8 Av, a full-assignment limit on long 8 Av waits, and a check that measured stationary waits come from executed movements. Repeating the 10 mph run with half-second motion steps completes all 554 trips with the same 381 exact on-time arrivals and the same maximum platform waits. The largest change in any final arrival is 0.5 seconds; the mean absolute change is 0.0016 seconds.

`fleet_reuse_investigation/assignment_audit.json` records the full assignment comparison. `comparison.json` records the old and new punctuality results and physical storage checks. `verification.json` records unchanged timetable fields, the 25-train count, allowed input changes, runtime file hashes and the half-second comparison. Previous outputs are preserved under `fleet_reuse_investigation/before/`.

Each current run contains `terminal_and_yard_waits.csv` and `long_canarsie_storage_checks.json` for inspection. The smaller-time-step run is stored under `physical_results/base_10mph_24h_step0.5s/`; its measured differences are in `verification.json`.

Run from this package directory:

```
rtk proxy .venv/bin/python -m pytest tests -q
rtk proxy .venv/bin/python scripts/run_physical_baseline.py --profile base_10mph --hours 24
rtk proxy .venv/bin/python scripts/run_physical_baseline.py --profile comparison_15mph --hours 24
rtk proxy .venv/bin/python scripts/run_physical_baseline.py --profile base_10mph --hours 24 --step-s 0.5
rtk proxy .venv/bin/python scripts/report_fleet_reuse.py
```

This validates the revised assignment for the checked L-only baseline. It does not establish zero-delay service, actual MTA operating practice, 28-day physical feasibility, or readiness for RL comparisons.
