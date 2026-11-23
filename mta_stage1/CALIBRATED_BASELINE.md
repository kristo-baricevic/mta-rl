# Calibrated L-line baseline — 22 November 2026

The nominal baseline now meets the target set before calibration: every requested trip completes, at least 99% of first departures and final arrivals are within 30 seconds, neither is more than one minute late, and no active terminal wait exceeds 30 minutes. The same settings pass a continuous second day and a half-second movement-step check.

| Measure | Previous 10 mph run | Calibrated 24 hours | Calibrated 48 hours |
|---|---:|---:|---:|
| Trips completed | 554/554 | 554/554 | 1,108/1,108 |
| First departures exactly on time | See historical trip records | **554/554** | **1,108/1,108** |
| Final arrivals with no positive lateness | 381/554 | 420/554 | 841/1,108 |
| Final arrivals within one second | See historical trip records | 545/554 | 1,090/1,108 |
| Final arrivals within 30 seconds | 525/554 | **552/554 (99.64%)** | **1,104/1,108 (99.64%)** |
| Final arrivals within one minute | 546/554 | 554/554 | 1,108/1,108 |
| Average final-arrival lateness | 10.47 s | **0.42 s** | **0.42 s** |
| Largest final-arrival lateness | 157.71 s | **49.43 s** | **49.43 s** |

“Exactly” allows one millionth of a second for arithmetic. Early final arrivals count as on time; passenger departures cannot leave early. Every requested trip remains in the counts. The 48-hour simulation retains trains and queues across midnight. Both scored days separately meet the target.

## What changed

- **Calibrated operating assumptions:** 20 mph on the modeled 8 Av Q11/Q13 and Canarsie Q841/Q843 crossovers; 60 seconds to prepare a train at a terminal. The speed restriction covers the full modeled 150 m train, correcting the earlier 155 m envelope. The 8 Av crossing approach now takes 60.19 seconds rather than 88.53 seconds. That remaining 0.19-second difference is reported, not rounded out of the lateness measurements.
- **Junction-specific protection:** protect each actual connector-to-track contact and each crossing between connectors, rather than treating a whole terminal switch area as one shared lock. Contacts include an assumed extra 10 m, in addition to full-train occupancy and the existing protection margin. Trains still cannot enter occupied track or conflicting crossings.
- **Timetable controller:** travel promptly through terminal approaches and departures, then wait at the platform when ahead of schedule. Give a ready passenger departure priority over a conflicting arrival or storage move when its route is clear. Keep a yard return's destination platform free of empty arrivals when that return is due to begin within two minutes. Empty Myrtle returns may use either existing physical Canarsie arrival path and retain the actual arrival platform for their next movement.

These are explicitly **research assumptions and baseline operating choices, not verified MTA speed limits or terminal instructions**. Mainline speed, acceleration, braking, minimum station stop, safety margins, 60-second yard reversals and 120-second Myrtle reversal preparation are unchanged. The public timetable, physical paths, original 25-train assignments, initial positions, and finite storage capacity are unchanged. A first-arrived-first-reused Canarsie assignment and several other trial settings were rejected; they are not active.

The physical settings should be fixed for future controller comparisons. The passenger-priority dispatch behavior is part of this timetable-following controller, not evidence that an RL controller has learned it.

## Remaining delays, including regressions

This is a near-perfect baseline, not literal zero delay everywhere. Among 12,509 station-to-station movements, 12,500 arrivals and 12,493 departures are within 30 seconds. The largest intermediate arrival and departure delays are 93.35 and 72.34 seconds. These trains recover time later in their trips.

The largest intermediate arrival delay occurs at East 105 St. The **original GTFS** has one train arriving at 10:09:30 and leaving at 10:13, while the following train is scheduled to arrive at 10:12 and leave at 10:15. Those platform stays overlap. The simulation preserves the requested times and makes the following train wait until the platform is clear; both final arrivals are on time. The exact original rows are retained in [east105_source_overlap.json](calibration/east105_source_overlap.json).

Other remaining delays include crossing waits at terminals and following a train through Myrtle. Giving a passenger departure priority can delay a competing arrival. Compared with the old 10 mph run, 13 trips have a later final arrival: seven by only 0.19 seconds, five by 17.56 seconds, and one by 20.90 seconds. No first departure worsens. All changes, including recovered intermediate delays, are retained in the per-trip and per-stop records.

## Validation and files

- **124 tests pass**, including unexpected stops, train reuse, storage, geometry contacts, crossing conflicts, blocked-platform arrivals, and the new dispatch priorities.
- All three accepted runs have no recorded occupancy, body-protection or motion-bound errors. All 25 trains finish in permitted storage/platform positions. Every long Canarsie break examined uses physical yard storage: 22 in 24 hours and 47 in 48 hours. No active terminal wait exceeds 15 minutes.
- The half-second run has identical first-departure times and final-arrival lateness for every trip. Some early final arrivals differ by up to 0.5 seconds; none changes the lateness results.
- Input hashes for all accepted runs match the current runtime and input files. Source data tables are unchanged. [Validated results](calibration/validated_results.json) contains individual-day results and the comparison checks.
- Accepted outputs: [24-hour run](physical_results/calibrated_service_24h/summary.json), [half-second run](physical_results/calibrated_service_24h_step0.5s/summary.json), and [48-hour run](physical_results/calibrated_service_48h/summary.json). Each folder includes resolved movements and duties, trips, stops, physical movements, protection waits, terminal-blocking traces, dispatch deferrals, per-stop lateness and worsened-trip records.

`calibrated_service` is now the command-line default through `configs/l_operating_assumptions.json`. Historical 10/15 mph profiles and their results remain available. The Python `LBaseline()` class retains its historical 10 mph default for existing fixtures; pass `profile='calibrated_service'` explicitly in new integrations.

From the workspace root:

```bash
rtk proxy outputs/mta_stage1/.venv/bin/python outputs/mta_stage1/scripts/run_calibrated_baseline.py
rtk proxy outputs/mta_stage1/.venv/bin/python outputs/mta_stage1/scripts/run_calibrated_baseline.py --hours 48
rtk proxy outputs/mta_stage1/.venv/bin/python outputs/mta_stage1/scripts/run_calibrated_baseline.py --step-s 0.5
rtk proxy outputs/mta_stage1/.venv/bin/python outputs/mta_stage1/scripts/report_calibrated_baseline.py
rtk proxy outputs/mta_stage1/.venv/bin/python -m pytest outputs/mta_stage1/tests -q
```

This completes the requested nominal-baseline calibration. It does not complete passenger transfers, expanded services, disruption tests, or RL training. Two-day confirmation uses the next day's published service; it is not independent validation against observed MTA operations. Earlier reports and development candidates are historical, not the current baseline.
