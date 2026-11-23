**Historical results:** See [the newer terminal-clearance fix and measurements](TERMINAL_CLEARANCE.md). The setup and Myrtle fixes below remain in place; their reported timings precede that additional fix.

# Normal-service dispatch fixes — 22 November 2026

The late initial positioning and premature Myrtle platform occupation are corrected. Both 24-hour runs now complete all 554 trips, with every final arrival within the established five-minute on-time threshold. This is not a zero-delay result: the exact measurements are below.

## Results

| Measure | 10 mph base | 15 mph comparison |
|---|---:|---:|
| Requested/completed trips | 554/554 | 554/554 |
| Final arrivals within five minutes | 554 (100%) | 554 (100%) |
| First departures within five minutes | 553 (99.8%) | 553 (99.8%) |
| Final arrivals within one minute | 511 (92.2%) | 517 (93.3%) |
| Final arrivals with no positive delay | 314 (56.7%) | 325 (58.7%) |
| Mean final arrival delay | 20.76 seconds | 14.75 seconds |
| Median final arrival delay | 0 seconds | 0 seconds |
| 95th-percentile final arrival delay | 115.18 seconds | 106.50 seconds |
| Largest final arrival delay | 280.75 seconds | 296.63 seconds |
| Largest first-departure delay | 324.73 seconds | 319.96 seconds |
| Vehicles finishing duties and storage | 25 | 25 |
| Conflicting reservations | 0 | 0 |

Mean arrival delay was previously 190.25 and 162.49 seconds. The fixes reduce it by about 89% and 91%. Counts use all requested trips, and arrival lateness is measured at the final stop. Departures are reported separately rather than being implied by the arrival result.

The scoring period, Sunday warm-up, two-hour finish period, timetable, trip-to-vehicle assignments, initial physical positions, 25-train fleet, speed limits, 120-second preparation, station stop time, and protection settings are unchanged.

## Changes retained

### Move remote trains before service needs them

The train initially stored at 8 Av now begins its empty movement during setup, reaches Canarsie, and waits in a physical yard slot. Its later yard exit is timed for its first passenger duty. It no longer attempts the full-line positioning trip just before the morning departure.

In the 10 mph run, L023 starts positioning on Saturday at 22:07:30 and finishes parking on Sunday at 01:04:27, well before its Monday duty. It still encounters a later yard/departure wait: its first passenger departure is 256 seconds late, but its final arrival is only 28.53 seconds late. Previously those delays were 1,198 and 2,543 seconds. The fix removes the late cross-line transfer, not every subsequent terminal wait.

### Wait off the through track at Myrtle

A short-turn train now:
1. Enters the existing middle-track stopping position.
2. Remains there for preparation and any remaining scheduled wait.
3. Requests its exit only when needed to reach the Manhattan-bound platform ten seconds before departure.

The first and second movements are separate protected requests. The full train fits beyond the junction while waiting; the later movement does not reserve the through tracks during that wait. If the train is already late, the full 120-second preparation is still required.

Across the nine observed turnbacks in warm-up and scoring, time between reaching the northbound platform and starting the next trip is now 10–11 seconds, instead of several minutes in the problematic cases.

## Trial rejected

A timetable-based platform preference was tested as an additional change. It favored paths with a lower predicted combined arrival and next-departure delay. The 10 mph average worsened to 23.52 seconds and two arrivals exceeded five minutes; the 15 mph average improved slightly to 13.85 seconds.

That rule was not retained. The final runs keep the original first-available-platform rule. The rejected code and results are saved in dispatch_investigation/rejected_berth_preference, and the retained two-change results were rerun afterward. No observed arrival times or timetable requests were changed to meet the target.

## Checks

- 90 tests pass, including all prior rolling-following and unexpected-stop tests.
- New regressions require setup-time positioning from 8 Av, a clear northbound route while a train waits on Myrtle's middle track, correctly timed platform entry, and the full preparation interval even when late.
- Both full runs retain all 25 trains, finish storage and have no pending requests.
- Reservation histories have no conflicts. Body-position checks find no unprotected samples or invalid motion bounds.
- Full stopping-distance checks pass; tiny negative numerical slack is below three trillionths of a metre, within the established 0.0001 m tolerance.
- Repeating the retained 1-second runs reproduces their service and safety summaries exactly.
- A full 0.5-second 10 mph run still completes all 554 trips within five minutes. Mean absolute per-trip arrival-time difference is 0.0073 seconds, and the maximum is 0.5 seconds.
- Current run input/code hashes match. Input files and original sources are unchanged.

## What is and is not established

The current one-day research baseline meets the existing five-minute arrival target and is close to 100% for departures. Literal zero delay is not achieved. Some arrivals are still up to 4 minutes 57 seconds late, and one departure per run exceeds five minutes.

The original path audit also shows that some terminal variants take longer than individual published intervals under the assumed speeds. Changing one platform preference did not consistently improve whole-day results. Further reductions need a better terminal/yard dispatch policy or better-supported operating inputs, with the same clear accounting of actual lateness.

This result does not complete the shared learning interface, passenger transfers, expanded-service model, or seven-day and 28-day physical validation. It is evidence for this fixed 24-hour baseline under the declared assumptions, not actual NYCT operating validation.

## Evidence and reproduction

- [Exact punctuality counts](dispatch_investigation/punctuality.json)
- [Before/after results](dispatch_investigation/comparison.json)
- [Myrtle waits and L023 first trip](dispatch_investigation/dispatch_checks.json)
- [Smaller-step comparison](dispatch_investigation/step_sensitivity.json)
- [Implementation](scripts/run_physical_baseline.py)
- [Regression tests](tests/test_dispatch.py)

```sh
rtk proxy outputs/mta_stage1/.venv/bin/python -m pytest outputs/mta_stage1/tests -q
rtk proxy outputs/mta_stage1/.venv/bin/python outputs/mta_stage1/scripts/run_physical_baseline.py --profile base_10mph
rtk proxy outputs/mta_stage1/.venv/bin/python outputs/mta_stage1/scripts/run_physical_baseline.py --profile comparison_15mph
rtk proxy outputs/mta_stage1/.venv/bin/python outputs/mta_stage1/scripts/run_physical_baseline.py --profile base_10mph --step-s 0.5
rtk proxy outputs/mta_stage1/.venv/bin/python outputs/mta_stage1/scripts/summarize_punctuality.py
```
