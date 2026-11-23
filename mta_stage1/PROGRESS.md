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

**Current status:** L-only physical simulation is implemented; see [PHYSICAL_BASELINE.md](PHYSICAL_BASELINE.md). Earlier entries below record the state at each previous stage.

# Stage 1 data audit — 2026-11-21

Scope: existing data, reproducible inputs, maps, and missing-data report. No simulator or training.

Source archive integrity: 289 files, 77,172,647 bytes; verifier passed with no additions or changes.

Rulings:
- Work in this isolated output package; preserve the source archive unchanged.
- Use the available Python 3.14.3 for data preparation, with an exact dependency record. Python 3.12 and PyTorch setup belong to the simulator/learner build and are not needed to validate source data.
- Include FX and 6X as variants of F and 6 while retaining the original IDs.
- Export source-validated inputs even if operational inputs remain blocked; a successful audit must not label unresolved track movements simulation-ready.
- Keep the user's single-agent workflow; review the results in the main agent.
- Task 1.1's reference to expanded values in old Task 8 is stale; expanded operating values remain required before Stage 2.4.

Pre-flight: Task 1.2 consumes Task 1.1 schedules and physical geometry. Passenger links must never enter the train graph. This build retains distinct tables and explicit readiness flags.

## Completed data work

- Source archive rechecked before and after work: 289 files, unchanged.
- Reproducible schedule/geometry/transfer export implemented in this isolated package.
- 24 L stops, 19 services including express variants, 224 schedule patterns and 159,141 dated development trips retained.
- Tests written before core functionality and output generation; final full suite: 18 passed.
- Source tables and assumptions reproduced in a separate directory: 40 files, zero byte differences.
- `--require-ready` returned exit code 2 as intended; audit mode returned 0.
- Three map sets saved as PNG/SVG/PDF; final PNG versions visually inspected.

## Review and fixes

Main-agent review performed to honor the single-agent instruction.

- Fixed Arrow dictionary columns with null members by decoding them before Parquet export. Source geometry bytes and field metadata remain retained.
- Fixed an incomplete boundary search: now checks external endpoints touching L interiors as well as L endpoints touching other tracks. Regression checks cover this and forbid inventing joins at crossing interiors. This found 17 external candidate contacts.
- Preserved shorter L trips and all F/6 express feed variants; no end-to-end-only filtering.
- Added ordered L station-to-main-track candidate checks without approving direction or terminal movements.
- Fixed map annotation/axis overlap, added station numbering and service-availability notes, and included surrounding geometry in review panels.
- Added the archived selection GeoJSON to source hashes because it participates in the extraction.
- Verified all 40 data/config files reproduce byte for byte and source archive remains unchanged.

## Remaining Stage 1 work

Stage 1 is not marked complete: approved physical paths/platform assignments and complete operating values are still missing. Full expanded physical path mapping is also outstanding. Finite vehicle assignment is an explicit Stage 2 responsibility. No simulator or learner was built and no training ran.

The source-data package is a bounded completion of this request to check existing data, identify gaps and prepare inputs/maps. It does not substitute a map for an approved train graph. All unresolved items have explicit next actions in `data/validation.json` and `DATA_REPORT.md`.

## 21 November: additional source acquisition

Downloaded official station records/outlines, historical L platform lengths, October OD and hourly entry data, August L operating schedules and source documentation. Reviewed the platform table and two archived terminal signal drawings visually. Added source hashes, platform conflicts, missing-hour checks and conservative next-trip candidate links. Midnight link dates and source-period mismatches remain explicit. No simulation paths enabled; no requests sent externally. See SOURCE_RESEARCH.md and checks.json.

## L-only operating-input review

Reviewed normal directions and all five stopping patterns; added 48 assumed platform positions and complete L development settings. Decoded missing starts from source train IDs, retained 100 uniquely supported midnight corrections, and checked chain coverage/cycles. Added a rest-to-rest timetable bound and stop-time sensitivity results. Terminal/Myrtle/East 105 paths and the November fleet remain explicitly incomplete. See L_OPERATING_REVIEW.md.

## L movement and fleet definitions

Added 96 geometry-supported research paths, 20 numbered yard berths and a fixed 25-vehicle assignment for all 14,748 requested trips plus 446 warm-up duties. Initial positions and first-duty positioning are explicit. Retained the 8 Av timing shortfall and incomplete joint execution checks; no on-time simulation result claimed. See L_MOVEMENTS_AND_FLEET.md.

## Provisional speeds and first baseline timing run

User-approved base crossover speed 10 mph, hypothetical comparison 15 mph, preparation 120 s. Both movement profiles and audits generated. Added timetable speed selection and fixed-fleet timing runner; four paired 24-hour checks, 554 requested trips each. Physical occupancy and protection are not implemented; Stage 2 remains open. See TIMETABLE_BASELINE.md and checks.json.

## L-only physical baseline implementation

Implemented continuous acceleration/braking, full-train track occupancy, explicit switch conflicts, both terminal berths, Myrtle reversals, empty positioning and fixed-fleet reuse. Completed both 24-hour speed profiles with all 554 requested trips and all 25 vehicles stored. No conflicting reservations or uncovered body samples. The full suite passes 57 tests. Original 126 source-manifest files remain unchanged.

Review fixed premature future-track locking, blocked initial Myrtle storage, early East 105 positioning, overly coarse yard section checks, final Canarsie berth selection and fleet additions after initialization. These are physical setup/control fixes; the original requested timetable and fleet assignments are retained.

Substantial delays remain (mean 9.95 minutes at 10 mph, 8.61 at 15 mph). The whole-next-stop protection rule is conservative and not real CBTC. Do not mark nominal on-time feasibility, RL readiness, full Stage 2, or the expanded simulation complete. This baseline engine uses stopping-movement tasks; the shared 20-second action/reset/step interface and mid-motion events remain integration work.
