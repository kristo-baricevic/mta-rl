# Do the two simple controllers differ?

Checked 23 November 2026. **They drive differently, but produce identical final-arrival lateness and first-departure times on this nominal L-line day.** The maximum-speed version mostly substitutes waiting at stations for slower travel between stations.

| Measure | Frozen timetable behavior | Maximum permitted speed |
|---|---:|---:|
| Trips completed | 554/554 | 554/554 |
| First departures exactly on time | 554/554 | 554/554 |
| Final arrivals within 30 seconds | 552/554 | 552/554 |
| Average final-arrival lateness | 0.416 s | 0.416 s |
| Worst final-arrival lateness | 49.434 s | 49.434 s |
| Average elapsed time between stations | 72.39 s | 55.63 s |
| Average stop at an intermediate station | 25.93 s | 43.44 s |

Final-arrival lateness is identical **for each trip**, not just in aggregate. Actual station departure times differ by at most 0.851 seconds. Of 12,509 station-to-station legs, 11,438 have arrival times that differ by more than one second. The final arrival timestamps of early trains need not be identical: early arrival counts as zero lateness.

For example, a train leaves 6 Av at 00:01:30. The timetable controller reaches Union Square at about 00:02:38, while the maximum-speed controller reaches it at about 00:02:18. Both depart Union Square at 00:03:00. The faster journey becomes a longer station wait.

On the 10,635 scored legs using the rolling mainline movement calculation, the chosen speed limit differs on 10,634. The timetable controller requests 5, 10 or 15 m/s almost everywhere; the maximum-speed controller requests the section's 20 m/s limit. These are requested limits, not a claim that trains instantly reach or continuously maintain those speeds. Acceleration, braking and protection still apply.

## What was held fixed

The experiment imports the frozen simulator unchanged and changes only `pace_to_target` on passenger-service tasks for the maximum-speed version. It retains scheduled departure constraints, minimum stops, target-based arrival-path ordering, terminal priorities, yard movements, the 25-train assignment and every physical input. Both begin at identical initial positions and run their own Sunday warm-up before the same scored Monday. Their states can diverge during warm-up because they are different controllers.

The timetable repeat exactly reproduces the frozen trip, stop, movement and protection-wait records. Both runs have identical input hashes, resolved paths and duties. Both complete physical checks without occupancy, body-protection or motion-bound errors. Frozen package verification still passes for all 1,192 manifest-listed files. No frozen source or result file was edited.

A separate 1 km fixture also confirms the distinction: arrival after 110 versus 70 seconds, followed by departure at 200 seconds in both cases. Saved results are in `toy_pacing_comparison.json`.

## Implication for the plan

There is no reason to treat a second nominal punctuality baseline as a major build milestone. The distinction is a small controller option and is now demonstrated. Proceed with the common controller interface using the frozen timetable baseline as the main reference.

Keep the maximum-speed option available for later comparisons. Earlier intermediate arrivals could matter once passenger transfers are modeled, but this experiment contains no passengers, disruptions or energy calculation and cannot establish benefits for those outcomes. It also does not implement the full shared controller interface required by Task 2.2.

## Reproduction and evidence

- Runner: `compare_baseline_controllers.py` (isolated subclass; core files unchanged).
- Summary/checks: `summarize_controller_comparison.py` and `controller_comparison.json`.
- Detailed outputs: `../mta_stage1/physical_results/controller_comparison_timetable_24h/` and `../mta_stage1/physical_results/controller_comparison_maximum_speed_24h/`.
- Each run saves pacing flags, selected rolling speed limits, per-leg times, physical movements, blocking traces and dispatch deferrals. The runner refuses to overwrite an existing comparison directory.

From the repository root, with the recorded dependencies installed:

```bash
rtk proxy python3 experiments/compare_baseline_controllers.py timetable
rtk proxy python3 experiments/compare_baseline_controllers.py maximum_speed
rtk proxy python3 experiments/summarize_controller_comparison.py
rtk proxy python3 mta_stage1/scripts/check_bundle.py
```

The two full simulations and the small fixture were executed for this comparison. The unchanged full test suite was not rerun; its frozen validation remains recorded separately.
