**Current baseline — calibrated and validated:** [Calibrated L-line baseline](CALIBRATED_BASELINE.md). All 554 trips start exactly on time; 552 finish within 30 seconds and all finish within one minute. Mean final-arrival lateness is 0.42 seconds. Confirmed over 48 continuous hours and with half-second steps; 124 tests pass. Timetable, physical paths and 25-train assignments are unchanged. The 20 mph terminal crossover and 60-second preparation values are labeled research assumptions. Earlier entries below are historical.

**Latest input audit (no operating changes):** [Why the 8 Av approach takes 88.53 seconds](APPROACH_AUDIT.md). Distance and motion arithmetic independently checked. The provisional 10 mph whole-train restriction explains most travel time; the 155/150 m envelope difference contributes only 0.59 seconds. Current local speeds and interlocking release boundaries remain unverified.

**Latest diagnostic (operating rules unchanged):** [One train, two trains and the busiest 8 Av hour](TERMINAL_DEMONSTRATION.md). Ten of 20 peak-hour arrivals have a 28.53-second clear-track path shortfall; one additional arrival and one departure wait for conflicting movements. The replay exactly matches 13,122 baseline movements. 117 tests pass.

**Latest baseline:** [Train assignments and storage checked](FLEET_REUSE.md). The real timetable and 25-train fleet are retained. No active terminal wait exceeds 30 minutes in either full-day run; all 22 long Canarsie breaks use yard storage. All 554 trips complete, with 546 final arrivals within one minute in each speed profile. Exact on-time arrivals are 381/392 and mean lateness is 10.47/4.78 seconds at 10/15 mph. 115 tests pass. Earlier results below are historical.

**Latest baseline:** [Zero-delay regression fixed](PUNCTUALITY_RECOVERY.md). Zero-delay final arrivals are now 410/421 at 10/15 mph, with mean delay 9.01/4.25 seconds. The reduced maximum arrival and departure delays and one-minute counts are retained. 112 tests pass. Earlier results below are historical.

**Latest baseline:** [Canarsie yard/platform coordination implemented](TERMINAL_COORDINATION.md). All 554 trips finish; final arrivals within one minute rise to 545/546 at 10/15 mph. Maximum first-departure lateness falls to 119/110 seconds. 101 tests pass. Some individual trips worsen; zero-delay service and full Stage 2 remain unmet. Earlier results below are historical.

**Latest baseline results:** [Terminal clearance bug fixed](TERMINAL_CLEARANCE.md). Mean final-arrival lateness is now 12.65/6.67 seconds at 10/15 mph; 535/544 of 554 arrivals are within one minute. All trips complete. 94 tests pass. Zero delay and the timetable-aware terminal planner remain unfinished. Earlier results below are historical.

**Latest dispatch results:** [Setup positioning and Myrtle waiting fixed](NOMINAL_DISPATCH.md). Both runs complete 554 trips; all final arrivals are within five minutes, with mean lateness of 20.76/14.75 seconds at 10/15 mph. Literal zero delay is not achieved. 90 tests pass. Earlier results below are historical.

**Latest update — rolling protection:** [Following by spacing and stopping distance](ROLLING_PROTECTION.md). Both profiles complete 554 trips with 25 trains; mean delay is 3.17 minutes at 10 mph and 2.71 at 15 mph. 87 tests pass, including unexpected stops. Earlier whole-section findings below are historical.

**22 November delay review:** [Causes, fixes and rerun results](DELAY_INVESTIGATION.md). All 554 trips complete in both profiles; average delay is now 6.20 minutes at 10 mph and 5.65 at 15 mph. All 25 vehicles finish storage; 68 tests pass. Earlier entries below are historical.

**Latest implementation:** [L-only physical simulator and baseline results](PHYSICAL_BASELINE.md). Both speed profiles complete all 554 requested trips using 25 reused trains; substantial delays remain. Full Stage 2 is still open.

**Current update:** [10 mph base, 15 mph comparison and first timetable timing run](TIMETABLE_BASELINE.md). Preparation remains 120 seconds. Earlier 5 m/s crossover settings and 22.69-second shortfalls are historical; the new maximum is 28.53 seconds. That report is a historical no-conflict estimate; see the physical baseline below.

**Latest movement/fleet update:** [L turnbacks, positioning and finite fleet](L_MOVEMENTS_AND_FLEET.md). This supplies the previously missing L operating definitions and records the remaining execution checks.

**Latest L-only review:** [Operating inputs and completion checks](L_OPERATING_REVIEW.md). This supersedes the earlier L-only assumption and candidate-link status below; original source findings remain unchanged.

# MTA RL — Stage 1 inputs and data audit

Checked 21 November 2026. **The source-data audit is complete; Stage 1 is not yet fully complete.** The schedules and geometry have been extracted and checked, but the files still lack approved train paths and operating settings. `data/validation.json` therefore reports `simulation_ready: false`.

## Start here

- [New downloads, platform review and operating-schedule findings](SOURCE_RESEARCH.md)
- [Station-outline evidence map](maps/platform_evidence.png)

- [Findings and missing data](DATA_REPORT.md)
- [L-line map and passenger connections](maps/l_line_and_transfers.png)
- [Full routes for the transfer study](maps/expanded_service_routes.png)
- [Terminal and neighboring-track review map](maps/terminal_review.png)
- [Coverage by service](data/coverage.json)
- [Checks and blocking items](data/validation.json)
- [Assumptions and unanswered parameters](configs/assumptions.json)

Each map is also available as SVG and PDF in `maps/`.

## What is in the package

`data/` holds Parquet tables for code, plus CSV copies of smaller tables for inspection. The original archive remains at `/Users/kristo/Repos/MTA_RL` and is unchanged. This package is local research output, not a public redistribution of the archive.

| Files | Meaning |
|---|---|
| `trip_templates`, `stop_times`, `service_patterns` | All scheduled trips/stops for L and the 18 connected services, including FX and 6X variants |
| `trip_instances_28day` | Dated trip IDs for 16 November–13 December 2026; development data, not final test cases |
| `calendar`, `calendar_dates`, `daily_service_counts` | Weekday/weekend/holiday availability throughout the saved feed |
| `stops`, `l_stations`, `routes` | Source station and service identifiers; station centres are not surveyed stopping positions |
| `direct_l_transfers`, `all_selected_transfers` | Passenger connections, kept separate from train tracks |
| `service_shapes` | Passenger route outlines for maps; never a physical track graph |
| `all_physical_tracks_native`, `all_track_parts` | Full-system physical geometry and attributes in EPSG:2263; native WKB and measured coordinates retained |
| `all_calibration_points_native`, `all_centerline_sequence` | Source calibration and track-component records |
| `l_track_parts`, `l_track_parts.geojson` | 42 selected track records, 43 separate pieces; GeoJSON is deliberately 2D |
| `station_track_candidates`, `l_path_candidates`, `l_section_candidates` | Geometric matches/order/lengths that still need operating review |
| `endpoint_candidates` | Nearby endpoints and interior contacts, including tracks outside the old L extract; none approved for movement |
| `source_manifest.json`, `bundle_manifest.json` | Source and generated-file hashes |

To reconstruct a stop timestamp, join a dated trip's `source_trip_id` to `stop_times.trip_id`, then add `arrival_s` or `departure_s` to `service_epoch_utc_s`. Preserve the service date and the dated `instance_id`. A trip after midnight can still belong to the preceding service day.

The 28-day table contains trips whose **service dates** fall in the window. It is not a ready-to-run continuous simulation start state. Before timed experiments, include preceding service-day trips still running at the start, perform the planned initialization period, and filter by actual timestamps. Schedule validation does not prove that a fleet can run the timetable.

## Rebuild and check

Commands below run from this package directory. Python 3.14.3 was used for this data audit; this does not select the eventual learner environment.

```
rtk proxy python3 -m venv .venv
rtk proxy .venv/bin/python -m pip install -r requirements.lock
rtk proxy .venv/bin/python scripts/build_inputs.py --archive /Users/kristo/Repos/MTA_RL
rtk proxy .venv/bin/python scripts/make_maps.py
rtk proxy .venv/bin/python scripts/map_platform_evidence.py
rtk proxy .venv/bin/python scripts/map_l_movements.py
rtk proxy .venv/bin/python -m pytest tests -q
```

`build_inputs.py` exits successfully when the audit finishes. To require simulation-ready inputs instead, add `--require-ready`; this currently exits **2** and lists the unresolved items. Broken schedule checks exit **1**. A successful audit must not be used as permission to ignore missing operating data.

The builder uses the preserved regular schedule, already labeled as including long-term supplements. It does not merge the separate supplemented feed or apply the saved General Order samples a second time. The original download records and source hashes are retained in `source_manifest.json`.

For output integrity, run `rtk proxy .venv/bin/python scripts/check_bundle.py`. Reproducibility evidence is recorded in `checks.json`; exact map PDF bytes can differ because of document creation metadata, so the independent rebuild check compares data/configuration files.

## Supplemental inputs

`build_inputs.py` also rebuilds the new tables from `sources_20261121/` when that local directory is present. The compact ZIP excludes raw downloads; retain the local directory for offline reproducibility. `data/supplement_validation.json` records coverage and limitations. See SOURCE_RESEARCH.md for table meanings, source dates, missing hours, platform conflicts and next-trip link checks.
# Latest 8 Av evidence review

See [8 Av speeds and terminal rules](EIGHTH_AV_SPEED_REVIEW.md) for published NYCT rules, current evidence gaps, and a reproducible speed-sensitivity calculation. No local speed limit has been verified and no model speed was raised to fit the timetable.

