**Frozen reference:** [L-only nominal baseline v1](../baselines/l-only-nominal-v1-2026-11-22/README.md) is the fixed comparison for subsequent experiments. Its read-only archive preserves code, processed inputs, settings and the three accepted runs. Do not overwrite v1; use a new version for future baseline revisions.

**Latest diagnostic:** Corrected merge ordering and overly broad crossover locks. The new six-train blockage clears in a local replay, the original seven blocking pairs pass, and 571 automated tests pass. See [repair evidence](../runs/blocking_repairs_20261204/MERGE_LOCK_REPAIR.md). The previous full-day attempt stopped during warm-up; full-network punctuality after these changes remains unmeasured. Timetable, fleet and frozen L reference are unchanged.

**December 4 status:** The user accepted the subsecond differences in the two-trip correction. The attempted full-day run exposed a large backlog and was stopped at the user’s request before finishing. No full-day pass or completion rate is claimed. A bounded diagnostic is now tracing the earliest sustained blocking chains and saving snapshots during execution. The real timetable, finite fleet and frozen L reference remain unchanged.

**December 4 Task 2.4 two-trip follow-up:** [Candidate and regression checks](../runs/one_line_timing_20261204/REPORT.md). Earlier empty departures and coordinated storage exits bring both 1-line trips in on time. All 184 due trips finish; no final-arrival delay worsens. Subsecond departure/intermediate differences remain, so strict no-regression acceptance is still open. The real timetable, finite fleet and frozen L reference remain unchanged. This does not complete Stage 2.

**December 4 Task 2.4 yard/terminal follow-up:** [Accepted rerun and remaining work](../runs/yard_timing_20261204/REPORT.md). All 184 trips due by the 4.5-hour cutoff finish, with no circular waits or detected protection violations. The real timetable, finite fleet and passenger-trip assignments remain fixed. Selected initial empty departures use measured travel allowances; storage prefers clear access; local exits release behind the train and protect their clearance platform. 543 tests pass and frozen L detailed replay is exact. Two 1 trips remain over five minutes late, and full-day, background-service and passenger validation still prevent Stage 2 completion.

**December 4 Task 2.4 validation:** [Overdue-trip investigation](../runs/expanded_fleet_20261203/OVERDUE_REPORT.md). Corrected opposing-track shortcuts, initial parking obstructions and local reversal coordination while preserving real stop times, the finite fleet and all vehicle-trip links. At the matched four-hour cutoff, 128/129 due trips finish instead of 91/129; all original 38 overdue trips finish during the continuation. Yard departure timing, later terminal queues, full-day validation and passenger/background-service integration remain unfinished. This does not complete Stage 2. 535 tests pass and the frozen L replay is exact.

**December 3 demand-scope correction:** The user approved matching demand to the same 19 services. Prepare a fixed population using nominal scheduled journeys of at most two hours, including waiting, walking and riding; retain unsupported/longer journeys in an exclusion report. Never remove included passengers because of simulated delays or unfinished journeys. Input errors still block validation. See [the rule and first-day results](2026-12-03-passenger-demand-scope.md). Expanded track and finite-fleet work remain unfinished; this does not complete Stage 1 or the expanded Stage 2 simulator.


**22 November implemented update:** [Calibrated L-only nominal baseline](../mta_stage1/CALIBRATED_BASELINE.md) meets the predeclared near-perfect timing target: all 554 first departures exactly on time, 552 final arrivals within 30 seconds, all within one minute. Confirmed over 48 continuous hours and with half-second steps; 124 tests pass. Stage 2.2 nominal calibration is complete under labeled assumptions; the rest of Stage 2 remains scoped below. Earlier assessment/status entries are historical.

**22 November strategy assessment (proposed, not implemented):** [L-only baseline reset](2026-11-22-mta-baseline-reset.md). Stop adding platform exceptions. First separate clear-track timing assumptions from queueing, then replace independent trip/platform/yard rules with one terminal dispatcher and automatic per-trip regression traces. Keep the existing physical engine, real timetable and 25 trains. This supplements Stage 2.2; current run results below remain the latest executed baseline.

**22 November assignment correction:** [Latest report](../mta_stage1/FLEET_REUSE.md). Oldest-ready assignment at 8 Av removes hours-long between-trip waits in the checked baseline; all 22 long Canarsie breaks physically use yard storage. Published trips and 25 trains retained. Both speed profiles complete 554 trips, 546 within one minute; exact on-time counts fall to 381/392. Full Stage 2 and continuous multi-day validation remain open. Earlier status entries below are historical.

**Latest baseline fix:** [8 Av platform planning restores zero-delay arrivals](../mta_stage1/PUNCTUALITY_RECOVERY.md) to 410/421 while retaining the reduced maximum delays. 112 tests and smaller-step validation pass. Full Stage 2 and longer-horizon validation remain open.

**Latest implementation:** [Canarsie yard/platform coordination](../mta_stage1/TERMINAL_COORDINATION.md) is complete for the one-day baseline. 101 tests pass; all requested trips complete, with 545/546 final arrivals within one minute. The report includes individual-trip regressions. Full Stage 2 and longer-horizon validation remain open.

**Latest baseline check:** [Terminal clearance fix](../mta_stage1/TERMINAL_CLEARANCE.md). 94 tests pass; both 554-trip runs finish, with mean final lateness 12.65/6.67 seconds. Smaller-step validation passes. Terminal planning, zero-delay feasibility, longer runs and full Stage 2 remain open.

**Latest nominal-baseline check:** [Setup positioning and Myrtle waiting fixes](../mta_stage1/NOMINAL_DISPATCH.md). Both profiles complete 554 trips with 100% of final arrivals and 99.8% of first departures within five minutes. Mean final delay is 20.76/14.75 seconds; literal zero delay remains unmet. 90 tests pass. This establishes the one-day five-minute performance check under the declared assumptions; full Stage 2, extended horizons, and RL readiness are not marked complete.

**Rolling-protection follow-up:** [Implementation and validation](../mta_stage1/ROLLING_PROTECTION.md): open mainline following now uses spacing and stopping distance, with protected junction admission. 87 tests pass, including unexpected stops; both full baselines and a 0.5-second sensitivity run complete all trips. Mean delay is 3.17/2.71 minutes at 10/15 mph. Large residual delays remain, so nominal-baseline and RL readiness gates remain open.

**22 November follow-up:** [Delay investigation](../mta_stage1/DELAY_INVESTIGATION.md): corrected terminal locks and positioning timing, revised the fixed assignment to avoid nominal Canarsie platform overload, and fixed final storage. Both profiles complete 554 trips with 25 vehicles; 68 tests pass. Whole-next-stop mainline protection remains conservative and RL comparisons remain blocked on baseline capacity validation.

# MTA RL implementation plan — six proposal stages

**Goal:** Recreate the German train-coordination method on all 24 L-line stops, then expand to connecting services and test passenger transfers. Seven-day and 28-day simulations evaluate both parts.

**Status:** Stage 1 data preparation started with user authorization on 21 November 2026. The [data audit, inputs and maps](../mta_stage1/README.md) are available. Source tables passed validation; physical path approval and operating parameters remain unresolved, so Stage 1 is not fully complete. Stage 2 controller/timing work has started; the L-only physical baseline is now implemented; learning interfaces, expanded operation, training and final experiments remain unfinished. The three earlier review passes and their fixes remain applicable.

**L-only review update:** [Operating inputs and completion checks](../mta_stage1/L_OPERATING_REVIEW.md) now records the normal track directions, all five mainline stopping patterns, 48 assumed platform positions, L-specific development parameters, and reviewed August train-chain fragments. The starting parameters pass an optimistic station-interval calculation, not a simulator test. Terminal/Myrtle/East 105 movement paths and a finite November fleet remain incomplete. Expanded-service work and the Stage 1 completion box remain open.

**Movement/fleet follow-up:** [L turnbacks, positioning and finite fleet](../mta_stage1/L_MOVEMENTS_AND_FLEET.md) supersedes the missing L movement/fleet items in that review. It supplies 96 prescribed research paths, 20 numbered yard berths, 25 fixed vehicles, initial positions and assignments for all 14,748 requested November-feed trips plus 446 Sunday warm-up trips. Terminal-variant shortfalls of up to 28.53 seconds are retained under the updated 10 mph base. L operating-input definitions are complete under labeled assumptions; joint execution, queueing and timetable performance remain Stage 2 checks. Full Stage 1 is still open for expanded-service work.

**Path convention:** File names beginning with `sim/`, `env/`, `control/`, `learning/`, or `evaluation/` are under `src/mta_rl/`; `data/` in a source-file list is under that package, while `data/derived/` is a repository output folder.

**Working rules:** Work in the main agent. Run shell commands through `rtk`. Keep the original research archive unchanged. Paths below are relative to `/Users/kristo/Repos/MTA_RL`; planning documents are saved in this chat's workspace. All commands below are planned implementation checks, not claims of completed tests.

**Read alongside:** [Accepted scope](../specs/2026-11-16-mta-rl-scope.md), [shared technical rules and interfaces](2026-11-16-mta-rl-technical-reference.md), and [review findings and fixes](2026-11-16-mta-rl-review-log.md).

| Proposal stage | Main deliverable | Completion check |
|---|---|---|
| 1. Validate maps, schedules, walking links, and passenger assumptions | Versioned inputs and a documented assumptions file | Required routes and transfers accounted for; missing data made explicit |
| 2. Build and check the simulator and simple train-control methods | Working L-only and connecting-service simulators | Movement, fleet reuse, boarding, transfers, and baseline service pass checks |
| 3. Verify learning and disruptions; measure compute needs | Tested learner, disruption generator, restart support, and final experiment settings | Correct learning arithmetic and measured runtime/memory support the plan |
| 4. Train the models and run seven-day tests | Saved trained models and complete seven-day results | Every planned comparison runs without changing the models during testing |
| 5. Run 28-day tests and vary disruption settings | Four-week results and disruption comparisons | Continuous state, complete accounting, and unchanged comparison rules |
| 6. Analyze results and prepare the report and presentation | Reproducible analysis, final report, and presentation | Findings trace to saved runs and clearly distinguish evidence from assumptions |

Each task follows the same cycle: write the named checks, implement the smallest working change, run the focused tests, inspect its output, then record a small local commit if using Git. Do not push or launch work beyond the user's authorization.

The L-only simulator and recreation must be established before claiming the transfer extension is complete. Small passenger fixtures may be built earlier for testing. Stages 1–3 prepare both final simulations; Stage 4 performs the actual training and comparisons, L-only first. Stage 5 must not tune models after seeing Stage 4 test results.

## Stage 1 — Validate maps, schedules, walking links, and passenger assumptions

**December 3 connecting-line physical inputs:** [Current build and checks](../runs/expanded_physical_approved_20261203/REPORT.md). The user approved the physical-gap rules and requested reuse of saved measurements. All 219 stopping patterns now have continuous prescribed paths, independently checked against all 36,688 connecting trips in the seven-day timetable. The selected paths use 1,373 measured platform/vehicle/track records, 13 shortest-fitting conflicting measurements and 268 labeled nominal lengths. Historical track order and train direction are preserved; exact locations of unlocated operating points are not invented. Actual parking slots, terminal/storage movements and November vehicle assignments remain unfinished. All 27 frozen L reference hashes are unchanged. This is progress on Tasks 1.1/1.2, not Stage 1 completion.

**Purpose:** Turn the saved research data into inputs the simulator can use, without inventing track connections, train assignments, or measured walking times.

**Prerequisites:** Read the repository instructions and preserve the archived source files. The earlier integrity check passed for 289 archived files; rerun it if the archive changes.

### Task 1.1 — Reproducible input build

**Files:** `pyproject.toml`, `requirements.lock`, `src/mta_rl/__init__.py`, `src/mta_rl/{config,records,cli}.py`, `src/mta_rl/data/{geometry,schedules,transfers,manifest}.py`, `tests/data/test_inputs.py`, `configs/smoke.toml`.

**Interfaces:** implement `build_inputs(DataConfig) -> InputBundle`; `DataConfig` supplies archive root, selected services, service dates, output root, and the assumptions file. Export tables for sections, platforms, paths, trips, and transfers plus checksums and an unresolved-items report.

- [ ] Resolve a Python 3.12 environment, verify GIS and PyTorch imports, and lock compatible package versions. Keep research requirements unchanged.
- [ ] Define and validate the assumptions file before its first simulation: per vehicle class length/capacity/car count/acceleration/braking/boarding rates, per section speed limit and protection margin, platform length, minimum stop time, terminal preparation/path, and walking-time model. Each value requires units, evidence or `synthetic_assumption`, and a development sensitivity range. Reject missing values; do not borrow fleet settings across lines merely because both are subway trains. Task 1.1 creates the schema and fixtures; expanded values are completed in Task 8.
- [ ] Test distinct physical track and passenger service IDs; preserve disconnected parts of `BMT-Q-3/4`; convert EPSG:2263 survey feet to metres; reject cross-level geometric crossings as connections.
- [ ] Test 25:10 service times, calendar exceptions, repeated source trip IDs on different dates, and New York daylight-saving days. A valid route visits every scheduled platform in order.
- [ ] Implement explicit endpoint candidates and a reviewed movement/stop crosswalk; unresolved essential links fail the build, not silently snap together. Save plotted graph and route coverage.
- [ ] Test missing vehicle blocks and missing walking paths produce explicit assumptions rather than fictional source values. Supplemented schedules must not also receive the same General Order change.
- [ ] Run `rtk proxy python -m pytest tests/data/test_inputs.py -q`; all cases pass. Build inputs with `rtk proxy python -m mta_rl.cli build-data --config configs/smoke.toml`; all required L routes resolved or a blocking report produced. A blocking report is not milestone completion.

### Task 1.2 — Document the full study coverage and passenger assumptions

**December 3 expanded-input continuation:** [Source build and remaining checks](../runs/expanded_setup_20261203/REPORT.md). The complete October OD extract (10,671,532 rows) is saved with per-partition count/sum checks; records outside the selected station set remain explicit. Whole weekday/weekend working schedules preserve all 19 study services, background-service evidence, and non-revenue movements. Pattern-specific mapping produces 775 geometry-backed connecting-service sections, with shared resources represented once. These are input-preparation results, not completion of expanded physical paths, operating assumptions, November fleet assignments, or passenger generation. The user approved multiple transfers within the same 19 services, and later approved the expanded operating settings. See [active continuation](../runs/expanded_setup_20261203/CONTINUATION.md) for implementation and current verification. All 398 tests pass; a new frozen L comparison is exact.

**Files:** `data/derived/{l,expanded}/coverage.json`, `configs/assumptions.toml`, `data/derived/transfer_links.parquet`, `tests/data/test_coverage.py`.

- [ ] List both directions and all 24 L stops, plus the full scheduled routes of A, C, E, F, M, G, J, Z, N, Q, R, W, and 1–6. Record calendar-dependent branches and services sharing modeled tracks.
- [ ] Record each passenger walking link separately from train tracks, including Livonia–Junius. Mark minimum transfer times and synthetic walking assumptions honestly.
- [ ] Record passenger origins/destinations, intended transfers, proposed demand levels, and low/base/high walking assumptions. Save the rule for generating passenger groups reproducibly.
- [ ] Require a source or a labeled assumption, units, and a sensitivity range for every operating parameter. Carry unresolved physical movements into a blocking report instead of silently guessing.
- [ ] Run `rtk proxy python -m pytest tests/data/test_coverage.py -q`; every included service and direct L transfer has a coverage entry, and no passenger link becomes a train connection.

### Deliverables

- Original source hashes, dates, calendars, and download/query records.
- L-only and connecting-service input tables, coverage reports, and annotated maps.
- A validated assumptions file covering trains, tracks, boarding, walking, and passenger demand.
- A list of unresolved source questions, each assigned to a later build check or explicitly blocking that configuration.

### Completion checks

- [ ] Task 1.1 data tests and Task 1.2 coverage tests pass.
- [ ] Required service paths are mapped; no essential connection is silently omitted. Physical movement behavior will still be tested in Stage 2.
- [ ] The absence of vehicle assignments and measured walking paths in the saved feed is handled explicitly.
- [ ] Inputs distinguish verified data from assumptions and are reproducible from preserved sources.

## Stage 2 — Build and check the simulator and simple train-control methods

**December 3 resumption:** Per-vehicle boarding/alighting rates now govern passenger service and incoming-transfer estimates, and the waiting comparison accepts per-vehicle rates. Frozen L results reproduce exactly. See [verification and remaining setup](../runs/setup_resumption_20261203/REPORT.md). This does not complete expanded physical inputs or the full expanded simulator.

**Started:** [Provisional speeds and first timetable timing baseline](../mta_stage1/TIMETABLE_BASELINE.md). Four 24-hour no-conflict timing runs are available. These earlier runs are superseded by the [L-only physical baseline](../mta_stage1/PHYSICAL_BASELINE.md): 57 tests pass; both profiles complete 554 trips with 25 reused vehicles and no reservation conflicts. Substantial delays remain. Tasks 2.1 and 2.2 remain partially open for the shared action interface, mid-motion events, the second baseline and capacity review. Implementation currently lives in the isolated input package rather than the planned src layout.

**Purpose:** Make trains and passengers move correctly before asking a model to learn how to control them.

**Prerequisites:** Stage 1 input schemas and the required data/assumptions for each fixture. Complete L-only operation before expanding the railway.

### Task 2.1 — Deterministic train movement and protection

**Files:** `src/mta_rl/sim/{engine,motion,protection}.py`, `tests/sim/test_motion.py`, `tests/fixtures/{single_train,two_trains}/`.

**Interfaces:** `Engine.advance(until_s: float, requests: dict[str,int]) -> list[MetricEvent]`; `Protection.resolve(state: SimState, requests: dict[str,int]) -> MovementPermissions`. `MovementPermissions` gives permitted distance/speed bounds per vehicle; it never changes the requested route. Define `SimState` and timestamped `MetricEvent` in `records.py`.

- [ ] Test a train accelerates, brakes to the platform, waits the configured minimum time, and clears a resource only after its rear passes the boundary.
- [ ] Test competing and opposing requests have one winner, an already pending request retains its age, and list/dictionary iteration order cannot select the winner.
- [ ] Test an obstacle between decision times, an occupied downstream section, and exact-time release. Neither train may overlap or jump through a blocked section.
- [ ] Implement the event phases and motion clipping rules in the technical reference, “Simulator rules”. Add a state digest for deterministic replay.
- [ ] Run `rtk proxy python -m pytest tests/sim/test_motion.py -q`; pass at 1/0.5/0.25-second limits. Store maximum position/arrival differences, with a proposed acceptance bound of two seconds for fixture arrivals and zero occupancy violations at every resolution.

### Task 2.2 — Fixed fleet and L-line baseline

**23 November interface implemented:** [Common controller interface and exact reproduction checks](../experiments/CONTROLLER_INTERFACE.md). Both simple controllers use the same immutable observation/action batches and reset/step wrapper. Full-day trip, stop, movement and waiting records exactly reproduce their reference runs. Fixed 20-second in-motion decisions and learning-specific observations/rewards remain Stage 3 work.

**23 November comparison:** [The two controller behaviors were checked](../experiments/CONTROLLER_COMPARISON.md). Maximum-speed travel substantially changes intermediate arrival times and station waits, but gives identical per-trip final lateness and first-departure timing on the nominal day. The behavior-distinction check is demonstrated; the common controller interface is now implemented as noted above. Keep the second option lightweight and reassess its evaluation value with passengers/disruptions.

**Files:** `src/mta_rl/sim/fleet.py`, `env/{environment,observations}.py`, `control/{depart,timetable}.py`, `tests/sim/test_fleet.py`, `tests/env/test_baselines.py`, `configs/l_nominal.toml`.

**Interfaces:** `assign_fleet(inputs: InputBundle, config: FleetConfig) -> FleetPlan`; `DepartWhenAllowed.act(DecisionBatch)` and `FollowTimetable.act(DecisionBatch)` implement `ControlMethod`. `FleetPlan` includes vehicles, offline assignment, starting locations, prescribed turnarounds and repositioning, and feasibility errors.

Implement the non-learning `RailEnvironment` reset/step wrapper and baseline observation fields in this task. Task 3.1 extends this same wrapper with the fixed model schema, rewards and episode flags; it does not introduce a second simulator. This avoids requiring an RL learner before the baseline timetable can run.

- [ ] Test offline assignment for two terminal trips; late actual arrival delays vehicle reuse without adding vehicles. An unfinished trip cannot donate its train to the next request.
- [ ] Define `DepartWhenAllowed`: request maximum safe speed after stop and departure constraints. Define `FollowTimetable`: choose the slowest positive speed that still reaches the next stop on time using a no-traffic travel estimate; otherwise maximum speed, with no early departure. At least one toy case must distinguish them.
- [ ] Test no early departure, no duplicate final-stop reward, terminal capacity, prescribed reverse movement, and a canceled request remaining in the requested-trip table.
- [ ] Run `rtk proxy python -m pytest tests/sim/test_fleet.py tests/env/test_baselines.py -q`.
- [ ] Run a 24-hour nominal L timetable and save feasibility/queue/trip reports. Extend through the finish period. Every nominal requested trip must have a physically realizable plan; report measured baseline completions separately from that feasibility finding.

### Task 2.3 — Passenger transfer engine

**Multi-train checks:** Tested three inbound trains, four connecting trains, and three groups together, plus late arrivals, repeated full trains, boarding delays, cutoff accounting, and 12 varied scenarios. Fixed missing repeated-left-behind trace events, a departure wake-up bug, and input-order rounding differences. Full suite: 187 tests passed. See [results and fixes](../experiments/MULTI_TRANSFER_REVIEW.md). Shared-track congestion and multiple successive transfers remain outside this fixture.

**Live integration, 2026-11-23:** Optional passenger events now use actual physical train arrivals and departures, and boarding/alighting can hold a train. Seven integration tests and a small actual L-timetable demonstration pass; the passenger-disabled 24-hour timetable run matches all frozen reference records exactly. See [live integration report](../experiments/LIVE_PASSENGER_TRANSFERS.md). Multiple transfer legs, expanded lines, and realistic passenger inputs remain; Task 2.3 is still partial.

**2026-11-23 progress:** Standalone passenger transfers implemented in `mta_stage1/scripts/passengers.py`, with small tested examples of walking, timed boarding, missed connections, and full trains. See [implementation details and remaining work](../experiments/PASSENGER_TRANSFERS.md) and [saved timelines](../experiments/passenger_transfer_demo/README.md). Integration with the physical simulator and multiple transfer legs remain; this task is not complete. The frozen train baseline is unchanged.

**Files:** `src/mta_rl/sim/passengers.py`, `data/transfers.py`, `tests/sim/test_passengers.py`, `tests/fixtures/two_services/`.

**Interfaces:** `generate_passengers(inputs: InputBundle, config: DemandConfig, seed: int) -> list[PassengerGroup]`; `PassengerEngine.handle(event: SimEvent, state: SimState) -> list[MetricEvent]`. Define `SimEvent` with timestamp, phase, stable ID and typed payload; identical ordering is used by `Engine`.

- [ ] Test arrival 10:00, walk two minutes, onward departure 10:05 gives three minutes of waiting; 10:01 departure is missed. Verify exact-time door closing according to the technical reference, “Simulator rules”.
- [ ] Test a five-person group and two remaining seats becomes two boarded plus three waiting, with total counts and times preserved.
- [ ] Test nonzero boarding time, passenger arrival exactly at door close, a requested departure with continuous platform arrivals, and an already-committed boarding operation. Apply the same ordering and departure cutoff to baselines and learned actions.
- [ ] Test intended connection canceled, express train skips required stop, last onward service of day, arrival at a crowded platform, and an out-of-system walk. None may remove passengers or count an impossible success.
- [ ] Test passenger-time integral: ten passengers waiting six minutes accumulate 60 passenger-minutes, even across group splits. Add walking and onboard time exactly once.
- [ ] Run `rtk proxy python -m pytest tests/sim/test_passengers.py -q` and export a readable timeline of a single transfer, independently checked against its specified timestamps.

### Task 2.4 — Connect the full set of subway services

**2026-12-02 L–G demonstration:** The existing L fleet now runs alongside full scheduled G routes in a bounded two-hour overnight window, including prior-service-day carry-in trips. Both services use the same physical clock, timetable controller, and passenger bridge. Eight end-to-end cases cover three walking times, a late inbound G, full G/L trains, group splitting, slow boarding, and trains without passengers. All 14 test passengers finish in every passenger case; all 17 scored L departures and 17 overlapping G trips complete. Slow boarding physically delays a G departure by 47 seconds. **308 tests pass**, and a fresh 24-hour L-only run exactly reproduces the frozen baseline. See [results, source hashes, assumptions, and route map](../runs/lg_transfer/REPORT.md).

- [x] Demonstrate L plus one connecting service with live transfers in both directions, actual train timestamps, capacity limits, and passenger accounting.
- [ ] Replace the demonstration's simplified G directional tracks/staging and one-vehicle-per-trip assignment with reviewed G operating inputs before claiming a validated G or expanded-network model. Include shared F operations where required.

The demonstration uses canonical GTFS shape distances, assumed G speeds/station times, and abstract staging extensions. It does not complete the full-service expansion, G terminal reuse, rush-hour capacity validation, transfer-aware RL, or long-horizon transfer studies. The combined full-expansion task below remains open.

**Files:** `src/mta_rl/data/{geometry,schedules,transfers}.py`, `src/mta_rl/sim/{engine,protection,fleet,passengers}.py`, `configs/expanded_baseline.toml`, `tests/data/test_expanded_routes.py`.

**Interfaces:** Reuse `build_inputs(DataConfig) -> InputBundle`, `assign_fleet(...) -> FleetPlan`, and the non-learning `RailEnvironment` from Tasks 1.1 and 2.2. Build the selected 19-service simulation with the same physical and passenger engines; do not require reward computation or trained models here.

- [ ] Start with L plus one connecting service to validate the mechanism, then build all 18 connecting services at full scheduled extent. De-duplicate shared physical resources; one track shared by two services is not two independent tracks.
- [ ] Validate unmodeled services sharing included tracks: use fixed prescribed background trips at modeled boundaries, with actual resource contention and no teleportation. Save an inclusion/boundary report for every service branch and calendar pattern.
- [ ] Test two services sharing a section see one occupancy record; delayed background entries queue outside the boundary instead of overlapping an occupied section. Background trip IDs/counts are fixed, and their delays/queues are logged even when excluded from the primary controlled-trip denominator. Do not recursively expand to every transfer from every added service.


- [ ] Run `rtk proxy python -m pytest tests/data/test_expanded_routes.py tests/sim tests/env/test_baselines.py -q`; save a complete day with baseline train control for each final simulation.
- [ ] Keep Stage 2 independent of the learner. Expanded baseline runs need the passenger engine and physical input coverage, not trained models. Reward and model-feature extensions belong to Task 3.4.

### Deliverables

- A deterministic simulator with train movement, protection, finite fleet reuse, and scheduled service.
- Two simple methods: depart as soon as allowed, and follow the timetable.
- Passenger arrival, walking, timed boarding, capacity, and transfer accounting.
- A working full L simulation and an expanded simulation covering the required connecting services, with shared tracks represented once.
- Readable timelines for single-train and passenger-transfer examples, plus baseline service reports.

### Completion checks

- [ ] No overlap of trains on exclusive track sections, impossible movements, or automatic replacement trains.
- [ ] Every passenger remains accounted for after walking, boarding, denied boarding, and group splitting.
- [ ] A feasible nominal schedule is established for each final configuration; unresolved infeasibility blocks learning comparisons.
- [ ] The full expanded service set passes route coverage checks. A two-service fixture alone does not complete this stage.
- [ ] Baseline behavior is repeatable from the same starting state and random choices.

## Stage 3 — Verify learning and disruption generation; measure compute needs

**Purpose:** Prove that the learning code is correct and determine how much training and testing the computer can support.

**Prerequisites:** Tested simulator and baselines from Stage 2. Small learner tests can use simple fixtures before the full expansion is ready; final compute measurements require both complete simulations.

### Task 3.1 — RL environment and one-process learner

**2026-12-02 repeated training:** Three new models, using seeds 7, 19, and 43, each received exactly 100,000 training examples. Each completed all 554 scored trips without further learning; 553 were within one minute, with mean final lateness from 0.91 to 2.29 seconds. These bounded runs establish repeatability of completion, not convergence or superiority to timetable control. Current full suite: **295 tests passed**. See [reproduction instructions](../experiments/L_ONLY_RELIABILITY.md) and [saved evidence](../runs/l_reliability/consistency/). Earlier dated progress notes below describe their then-current scope.

**2026-12-01 observation review:** Added current and upcoming speed limits, departure/arrival-target timing, station/terminal state, physical clearance for the preferred and any alternative route, and protected distance ahead. The v3 learner uses a versioned 36-input schema with fresh three-pass training; dynamics/reward remain v2. See [information audit and current comparison](../experiments/OBSERVATIONS_V3.md). Multi-seed generalization and distributed collection remain incomplete.

**2026-12-01 control extension:** Added optional departure holding and online terminal-approach speeds, retaining physical protection and the unchanged legacy runner. The v2 reward penalizes ongoing arrival/departure lateness in addition to stop completion. Fresh three-pass training and a full-day comparison use the same extended physical model for timetable and RL policies. See [control/reward definition and saved results](../experiments/PUNCTUALITY_V2.md). This is a punctuality extension rather than the original German stop-only reward; it does not complete the multi-worker or transfer studies.

**2026-12-01 progress:** Implemented single-worker dueling Double DQN, prioritized replay, trip-separated three-step returns, masks, and learner checkpoints. The simple signal task learned both correct actions with two seeds; a bounded L-line run collected 10,495 examples and made 2,607 updates. Full suite: 213 tests passed. See [results, settings, and remaining work](../experiments/SINGLE_WORKER_DQN.md). The bounded L run used warmup trips, not the scored day; distributed collection and end-to-end simulator restart remain incomplete.

**2026-11-24 progress:** Added the L-only 20-second environment and per-trip transition collector, in-motion mainline speed requests, ordered +1 stop rewards, trip completion, cutoff handling, and vehicle reuse tests. See [code, decisions, and reproduction commands](../experiments/L_ONLY_RL_LOOP.md). Replay, neural learner/optimizer, Double DQN targets, and the learning-curve demonstration remain unimplemented in this loop; Task 3.1 is partial.

**Files:** `src/mta_rl/env/{environment,observations,rewards}.py`, `learning/{model,returns,replay,learner}.py`, `tests/env/test_observations.py`, `tests/learning/test_targets.py`, `tests/learning/test_replay.py`.

**Interfaces:** implement `RailEnvironment`, `Replay`, and `Learner` from the technical reference, “Files and interfaces”. Input dimensions are generated from and hashed with the observation schema; no hidden variable-sized features.

- [ ] Test permuted train storage gives identical ordered observations/actions. Changing hidden clearance time alone cannot change an observation or action mask.
- [ ] Test a changed future walking draw or incident revision leaves current observations and masks unchanged until the information becomes available. Test true scenario end versus temporary collection cutoff produces different bootstrap flags without resetting physical train identity at trip completion in Part 2.
- [ ] Test rewards `[1,2,3]`, gamma=0.5, and next value 4 give `1+1+0.75+0.5=3.25`; terminal return gives 2.75. For Double DQN, online scores `[9,8]` and target `[2,100]` must bootstrap from 2, not 100.
- [ ] Test terminal all-invalid next masks never call argmax; collection cutoffs bootstrap from real saved state; buffers never cross episode IDs; final-stop reward cannot be farmed by reentering.
- [ ] Test replay probabilities sum to one, importance weights are finite, and priorities for overwritten slot generations are ignored.
- [ ] Run `rtk proxy python -m pytest tests/env/test_observations.py tests/learning -q`.
- [ ] Train a small deterministic waiting example with an obvious better action and save its learning curve. This checks the learning loop, not MTA effectiveness. A failure blocks scaling.

### Task 3.2 — Disruptions and long-running state

**2026-12-02 implemented and checked:** `mta_stage1/scripts/random_disruptions.py` generates random entry restrictions and per-vehicle distance-based breakdowns, including empty-train distance and recovery. Tests cover repeatability, event statistics, overlapping restrictions, movement-step failures, and incident cutoff. A matched zero-event/random-event day completed all 554 trips in both cases. The random run had four breakdowns (including warm-up) and three entry restrictions under explicitly assumed rates. A separate seven-day nominal timetable run completed **3,714/3,714** trips with the same 25 trains and no overnight resets. Entry restrictions let already committed movements clear; they are not sudden obstacles under moving trains. Failure-enabled empty movements are interruptible, so their zero-event comparison uses that same optional mode. **Delayed incident announcements remain unfinished.** See [scope and commands](../experiments/L_ONLY_RELIABILITY.md).

- [x] Verify distance accounting for physical trains, including empty movements and trip reuse.
- [x] Check random event statistics and repeatability, zero rates, overlapping restrictions, and failure/recovery while moving.
- [x] Save a seven-day timetable run with one continuous physical state and retained pending departures.
- [ ] Add delayed announcements and test that information stays hidden until announced.

The original combined checks below remain open where they include delayed announcements or the earlier proposed file layout.

**2026-12-01 controlled tests:** Added optional temporary passenger-train stop orders with physical braking, overlapping-order handling, recovery, and hidden future times. A short real L-line training/evaluation experiment includes the East 105 St missed-departure case and separately declared disruption timings. See [scope, commands, and results](../experiments/CONTROLLED_DISRUPTIONS.md). This is a deterministic development check; random failures, mileage accounting, delayed announcements, and seven-day continuity remain incomplete.

**Files:** `src/mta_rl/sim/disruptions.py`, `tests/sim/test_disruptions.py`, `configs/l_disrupted.toml`.

**Interfaces:** `make_disruptions(config: DisruptionConfig, streams: RandomStreams) -> list[Disruption]`; `advance_vehicle_hazard(vehicle, travelled_m: float) -> FailureEvent | None`. `RandomStreams` holds independent generators keyed by demand, infrastructure, vehicle failure index, exploration, and replay sampling.

- [ ] Test zero event rate, interval boundary events, multiple restrictions on one track, announcement after physical onset, and failure during a movement step.
- [ ] Test a ten-car train traveling one mile adds ten car-miles; a stopped train adds zero. Different control methods share thresholds even if failure clock times differ.
- [ ] Over repeated synthetic intervals check event mean/variance against the requested Poisson model with predeclared broad statistical tolerance; zero-rate and deterministic timestamp cases remain exact tests.
- [ ] Run `rtk proxy python -m pytest tests/sim/test_disruptions.py -q`; save one seven-day baseline run with no midnight resets and retained backlog. No need to implement alternative generators.

### Task 3.3 — Parallel collection, restart, and profiling

**2026-12-02 asynchronous follow-up:** `AsyncTrainer` now accepts whichever worker finishes first and assigns its next batch before learning, with one outstanding batch per worker and exact reserved budgets. A save request drains outstanding work before atomically saving worker states, unsent buffers, and the accepted ledger. Sending and receiving both have time limits; worker failure prevents continuation or a new checkpoint. All **301 tests pass**. Actual four-worker L-line restoration retained state and accounting through a partial final budget. The sequential 100,000-example development comparison took 51.39 seconds with rounds and 46.75 seconds asynchronously; this single short comparison is not a general speedup guarantee. See [implementation and scope](../experiments/ASYNC_COLLECTION.md) and [full-day results](../runs/async_collection/REPORT.md). The earlier synchronous limitation below is superseded by this follow-up.

**2026-12-02 implementation:** `parallel_collection.py` runs one central learner with actual spawned collectors. It enforces exact accepted-example budgets, bounded batches, duplicate rejection, weight refresh, and fail-closed handling of worker crashes. `training_restart.py` saves the learner and action history atomically; restoration replays train actions to rebuild the simulator, then verifies state. Actual L-line checks reproduced subsequent rewards/model updates across midnight and across a two-worker restart, including an incomplete final batch. The tested single-worker and two-worker checkpoints together occupied 17.95 MB; single-worker reconstruction took 36.90 seconds. **Collection currently uses synchronous rounds; fully asynchronous APEX remains unfinished.** The measured 1/2/4-process results and chosen development setting are recorded in the [reliability report](../runs/l_reliability/REPORT.md). Expanded/passenger-heavy measurements remain required.

- [x] Exercise two and four actual processes, exact budgets, duplicate/conflicting IDs, worker crashes, and clean shutdown.
- [x] Verify atomic round-boundary checkpoints, corruption rejection, pending buffers, and identical next accepted work after restart.
- [x] Verify actual L-line state and next learning updates after replay-based restart, including an interruption spanning midnight.
- [x] Complete asynchronous collection with bounded outstanding work, exact budgets, and verified checkpoint accounting; other German-experiment fidelity choices remain separate.
- [ ] Repeat compute/storage measurements with the passenger extension before fixing final study budgets.

**Files:** `src/mta_rl/learning/{workers,checkpoint}.py`, `tests/learning/test_workers.py`, `tests/learning/test_restart.py`.

**Interfaces:** `run_training(config: TrainingConfig) -> RunIndex`; `save_checkpoint(path, state: TrainingState)` and `load_checkpoint(path) -> TrainingState`. `TrainingState` includes models/optimizer, replay slots/generations, per-agent buffers, worker snapshots, all RNG states, accepted transitions, update credits and pending messages.

- [ ] Test two actual spawned collectors send separately identified experience, refresh weights, and obey bounded queues; test worker crash, stale priorities, duplicate-message IDs, and orderly shutdown.
- [ ] Test the final partially accepted batch, exact transition quota, replay-update credits, and restart just before budget exhaustion. No run gets extra learning because it had more workers or restarted.
- [ ] Implement checkpoint barrier: pause collectors at decision boundaries, finish/acknowledge in-flight batches, freeze learner, atomically write snapshot directory and completion marker, then resume. Incomplete checkpoint directories are rejected.
- [ ] Test CPU one-worker uninterrupted versus resumed trajectory, rewards, and next update match. For asynchronous multiworker runs, checkpoint recovery guarantees no lost/duplicated accepted work; do not promise bit-identical scheduling across launches.
- [ ] Run `rtk proxy python -m pytest tests/learning/test_workers.py tests/learning/test_restart.py -q`.
- [ ] Profile 1/2/4 workers for 15 wall-clock minutes after warm-up, record total and per-process memory, transitions/sec, simulated time/sec, update cost, queue stalls, CPU thread count, and storage/day. Repeat after the passenger extension; L-only timing cannot predict systemwide cost.

### Task 3.4 — Add transfer observations, rewards, and a simple connection-holding comparison

**2026-12-03 correction:** The previous one-decision pilot was a deviation from this plan, not completion of Task 3.4. Its artifacts remain historical and its scores are excluded from the planned experiment. The [conformance record](2026-12-03-plan-conformance.md) maps the original requirements to corrected code and outstanding checks. New code uses the three speed actions, 20-second physical-vehicle episodes, complete passenger journeys, the shared reward formula, and the existing APEX collector/learner pipeline with the written settings. The known-action learning check, passenger holding checks, and an exact frozen-baseline reproduction have passed. Training starts after timetable warm-up. Full-day scenario coverage, passenger-heavy profiling and direct state restoration still block completion; the seven-/28-day studies remain required.

**2026-12-02 bounded implementation:** `experiments/lg_passenger_rl.py` adds transfer observations and a separate passenger-time reward to the existing DQN learner. One physical L–G connection chooses a 0/20/40/60/80-second hold; the original riders' time through the next station is included. Both transfer directions, high and low loads, full trains, and missed connections are included in the [pilot plan](2026-12-02-lg-passenger-reward-plan.md). This is a one-decision learning test, not completion of the full-network or continuing-vehicle tasks below. The comparison rule uses the same observations and waits only when estimated saved waiting time exceeds the time added for people aboard, including boarding duration. Full-network and continuing-vehicle checks below remain unfinished.

**Files:** `src/mta_rl/env/{observations,rewards}.py`, `control/transfer_rule.py`, `configs/{expanded_stop,expanded_transfer}.toml`, `tests/env/test_transfer_reward.py`, `tests/data/test_expanded_routes.py`.

**Interfaces:** `compute_rewards(events, state, mode: RewardMode) -> dict[str,float]`; `ConnectionHoldRule.act(DecisionBatch)` uses the same observation and action limits. Expanded input build reuses `build_inputs` with the selected 19-service set.

- [ ] Test success earns reward once and terminal penalty once; changing active train count cannot change normalization. Finishing a trip must not end Part 2 physical-vehicle experience.
- [ ] Test a transfer succeeds after the arriving vehicle changes trip: reward reaches the same continuing physical-agent episode. Compare the two Part 2 reward modes using identical episode boundaries, shared-reward normalization, features, and schedules. Record this as an extension to the Part 1 setup.
- [ ] Build a holding example with one arriving passenger and 100 onboard: excessive holding must cost more than the saved transfer reward under the selected weights. Test the reverse high-transfer/low-onboard case and the intentional holding limit.
- [ ] Define a simple transfer rule: after scheduled departure, hold up to the same maximum only if a currently observable approaching group's saved onward wait exceeds the passenger time added to onboard/waiting groups. Use estimates from current information, not hidden future state. It is a baseline for the transfer extension, not another learned model.
- [ ] Run `rtk proxy python -m pytest tests/env/test_transfer_reward.py tests/data/test_expanded_routes.py -q`; repeat Task 3.3 profiling on full passenger runs. Do not label subset runs as the expanded final study.

### Task 3.5 — Build the evaluation tools and check result accounting

**Files:** `src/mta_rl/evaluation/{runner,metrics,report}.py`, `tests/evaluation/{test_accounting,test_pairing,test_manifest}.py`, `configs/evaluation.toml`.

**Interfaces:** implement `run_evaluation(EvaluationManifest) -> RunIndex`; `summarize(index: RunIndex) -> ReportBundle`. `ReportBundle` includes tables, plots and a Markdown explanation of assumptions, failures and scope.

- [ ] Test 100 scheduled trips with 80 completions gives 80%, even if 20 never spawn. Ten passengers left traveling at cutoff remain unfinished, not zero-duration successes.
- [ ] Test paired runs start from identical snapshots and demand; seven- and 28-day test streams are disjoint; model hashes remain unchanged throughout testing.
- [ ] Test two-hour finish period forbids new trips/external passengers/new incidents but allows existing passengers to walk and board existing trains and existing restrictions to clear. Report in-window and finish-period completions separately.
- [ ] Checkpoint and resume a baseline evaluation across midnight, a still-blocked track, and a pending passenger walk; final counts and state digest must match the uninterrupted CPU run. Repeat on a small 28-day fixture with bounded logs to check memory growth and counter persistence before a full-size run.
- [ ] Test safety violation or simulator crash marks the run invalid/incomplete, preserves evidence and stops execution. It is not silently dropped or scored as an ordinary service failure. A real blocked-route failure remains in outcome counts.


- [ ] Run `rtk proxy python -m pytest tests/evaluation -q`; confirm the output distinguishes train-control failures from simulator errors and incomplete runs.

### Task 3.6 — Fix the training and evaluation settings after measuring cost

**Files:** `configs/experiment_manifest.json`, `configs/evaluation_7day.toml`, `configs/evaluation_28day.toml`, `runs/development/compute_report.md`, `tests/evaluation/test_manifest.py`.

- [ ] Measure both simulations with one, two, and four processes, including passenger-heavy and disruption-heavy examples. Estimate storage and checkpoint size as well as runtime and memory.
- [ ] Set the worker count, training amount, reward settings, checkpoint-selection rule, test repetitions, starting-state procedure, and matched comparison cases before final training.
- [ ] Reserve separate random choices for development, seven-day tests, and 28-day tests. Set the disruption variations for Stage 5 now, not after seeing which settings favor a model.
- [ ] Record the expected total runtime and the conditions that require reducing repetitions or revisiting scope. Do not restore the old fixed 928-run promise.
- [ ] Run `rtk proxy python -m pytest tests/evaluation/test_manifest.py -q`; missing model slots, overlapping test/development scenario IDs, or an unaffordable declared budget must be reported before final runs. Model hashes are filled when Stage 4 training finishes; evaluation requires them.

### Deliverables

- Checked observations, rewards, three-step returns, replay sampling, and Double DQN updates.
- One verified disruption generator and correct handling of overlapping problems.
- Working multi-process collection, bounded memory use, and restart support.
- Transfer-aware reward tests and a simple connection-holding method for comparison.
- Evaluation tools and a written compute report for both simulations.
- Frozen training and test settings, including seven-day and 28-day cases and planned disruption variations.

### Completion checks

- [ ] All learning arithmetic, hidden-information, reward-counting, and restart tests pass.
- [ ] A small learning example demonstrates the code can learn the known useful action; this is not a claim of improved MTA service.
- [ ] At least two collection processes work correctly before describing the method as distributed APEX; four is chosen only if useful.
- [ ] Full-size runtime and memory measurements support the selected work budget.
- [ ] Test cases and model-selection rules are fixed before final training, with no hidden future information available to a method.

## Stage 4 — Train the models and run seven-day tests

**Purpose:** Establish the L-line recreation result, then test the extension to passenger transfers over a continuous week.

**Prerequisites:** Stage 3 completion checks and an affordable final experiment manifest. These are full research runs, not the earlier debugging examples.

### Task 4.1 — Train and select the final model versions

**Files:** `configs/{l_nominal,l_disrupted,expanded_nominal,expanded_stop,expanded_transfer}.toml`, `runs/<training_id>/`, `runs/selected_models.json`.

**Interfaces:** Reuse `run_training(TrainingConfig) -> RunIndex` and the saved-model format from Task 3.3. Do not build a second training path.

- [ ] Train the L-only normal-service and disruption-trained versions first, using the declared repetitions and equal training allowance within the comparison.
- [ ] Save the L recreation result and its differences from the German experiment before claiming the transfer extension.
- [ ] Train expanded normal-service and disruption-trained stop-only versions, then the transfer-aware version. Keep shared reward normalization, physical-train episode rules, model inputs, and training allowance identical for the reward comparison.
- [ ] Select checkpoints using only the rule and development cases fixed in Stage 3. Save all training results, including unsuccessful learning attempts.
- [ ] Record each selected model's hash, input/reward schema, training settings, and source run. Stop training updates before final evaluation.
- [ ] Use `rtk proxy python -m mta_rl.cli train --config <training-config>` for each manifest entry; completion requires the full accepted-training amount and a loadable checkpoint, not just a process exiting.

### Task 4.2 — Run and verify the seven-day comparisons

**Files:** `configs/evaluation_7day.toml`, `runs/evaluation_7day/run_index.json`, `runs/evaluation_7day/summary.md`.

**Interfaces:** Reuse `run_evaluation(EvaluationManifest) -> RunIndex` from Task 3.5 with `horizon_days=7` and the selected model hashes.

- [ ] Run all declared L-only and expanded comparisons against the same schedules, passengers, starting states, and appropriate shared disruption draws within each case.
- [ ] Keep trained models unchanged. Run seven continuous days followed by the declared two-hour finish period; do not reset trains, walking passengers, or waiting groups at midnight.
- [ ] Retain canceled, unstarted, unfinished, and capacity-denied outcomes. Preserve failed/incomplete run records rather than quietly removing them.
- [ ] Run `rtk proxy python -m mta_rl.cli evaluate --config configs/evaluation_7day.toml`; verify every manifest entry appears in the run index with an explicit status and matched input/model hashes.
- [ ] Produce a preliminary comparison table for scheduled trips, completed journeys, transfers, delays, queues, and runtime. Do not tune models using these final-test results.

### Deliverables

- Selected trained models with their training records and reproducible settings.
- A documented L-only recreation result followed by the transfer extension comparison.
- Complete seven-day result files for both simulations and a preliminary summary.

### Completion checks

- [ ] Every declared training repetition either completes its frozen budget or remains explicitly incomplete; missing runs are not presented as success.
- [ ] Model hashes remain unchanged throughout testing, and comparison cases use matching inputs.
- [ ] Both required simulations complete their planned seven-day comparisons with correct accounting and no simulator-invariant failures.
- [ ] Stage 5 settings remain those fixed in Stage 3. If a code defect is found, identify and rerun all affected results under the corrected version.

## Stage 5 — Run 28-day tests and vary disruption settings

**Purpose:** Check whether service remains stable over four weeks and how the methods behave when disruptions last longer or happen more often.

**Prerequisites:** Valid seven-day results, selected frozen models, and the four-week/test-variation plan fixed in Stage 3. Stage 4 results are not permission to retune before Stage 5.

### Task 5.1 — Run continuous 28-day comparisons

**Files:** `configs/evaluation_28day.toml`, `runs/evaluation_28day/run_index.json`, `runs/evaluation_28day/weekly_metrics.parquet`.

**Interfaces:** Reuse `run_evaluation(EvaluationManifest) -> RunIndex` with `horizon_days=28`. Use separate scenario streams from the seven-day final tests.

- [ ] Run the declared L-only and expanded comparisons with the same selected models and comparison rules used in Stage 4.
- [ ] Preserve trains, passenger queues, ongoing walks, breakdowns, and unfinished trips across all 28 days. Use checked restart support if a run is interrupted.
- [ ] Produce results for each week as well as the complete run, distinguishing growing delays from the simple fact that a longer run contains more events.
- [ ] Run `rtk proxy python -m mta_rl.cli evaluate --config configs/evaluation_28day.toml`; check every planned run, model hash, date range, and finish-period rule.

### Task 5.2 — Run the planned disruption variations

**Files:** `configs/evaluation_variations.toml`, `runs/evaluation_variations/`, `runs/recovery_comparisons/`.

- [ ] Run the development-frozen variations in disruption frequency and duration, changing one setting at a time where that is the declared comparison.
- [ ] Include the controlled blocked-track case and its otherwise matching no-blockage run. Compare queues, delays, trip completion, and train spacing after the track becomes usable again.
- [ ] Keep schedules, passenger demand, model weights, and all unrelated settings unchanged within each comparison.
- [ ] Run `rtk proxy python -m mta_rl.cli evaluate --config configs/evaluation_variations.toml`; save unsuccessful service outcomes and cases that do not recover before the test ends.

### Deliverables

- Complete 28-day results for both simulations, including weekly service and queue reports.
- Results for the declared disruption frequency/duration settings.
- Recovery plots comparing blocked-track tests with matching tests without the blockage.
- Runtime, memory, restart, and incomplete-run records.

### Completion checks

- [ ] Every reported four-week result covers a continuous 28-day state history rather than four reset weeks.
- [ ] All declared tests have explicit completion/failure status and reproducible inputs.
- [ ] Only the specified disruption setting differs within a variation comparison.
- [ ] Recovery is not inferred solely from a smaller queue when trips or journeys have been lost.
- [ ] No test-driven model changes occur without declaring a new experiment and fresh final-test scenarios.

## Stage 6 — Analyze results and prepare the report and presentation

**Purpose:** Answer the two research questions using the saved evidence, including cases where RL does not improve service.

**Prerequisites:** Stages 4–5 run indexes and their explicit incomplete/invalid records. Failed runs are accounted for; invalid simulation runs must be repaired and rerun before being treated as scientific results.

### Task 6.1 — Produce the final analysis and reproducible result package

**Files:** `src/mta_rl/evaluation/report.py`, `tests/evaluation/test_report.py`, `reports/{results.md,figures/,tables/}`, `runs/final_run_index.json`.

**Interfaces:** `summarize(RunIndex) -> ReportBundle` reads saved runs and produces tables, plots, and explanations. It must not silently launch training or alter raw results.

- [ ] Generate train completion, arrival delays, spacing, passenger journey completion, successful/missed transfers, passenger time, queues, safety-system blocks, and runtime for each required comparison.
- [ ] Compare whole matched scenarios and show each separate training attempt. Explain limited repetitions instead of treating thousands of passengers as thousands of independent experiments.
- [ ] Report per-service outcomes as well as totals so improvements on one line cannot hide worse service elsewhere. Show unfinished journeys alongside travel-time summaries.
- [ ] Test a saved miniature result set with known completion percentages and differences using `rtk proxy python -m pytest tests/evaluation/test_report.py -q`; validate every chart/table against its source run IDs.
- [ ] Run `rtk proxy python -m mta_rl.cli report --run-index runs/final_run_index.json`; reproduce the report from saved data without retraining.

### Task 6.2 — Write the report, prepare slides, and hand off the project

**Files:** `reports/final_report.tex`, `reports/references.bib`, `reports/presentation/`, `reports/reproduction.md`, `reports/limitations.md`.

- [ ] Write the final report in the course template: introduction, related work, technical approach, experimental results, and conclusion/future work. Keep proposal claims separate from measured results.
- [ ] Explain the L-only recreation first, then the transfer extension. Include the essential formulas, short pseudocode, route map, and result figures with plain-language explanations.
- [ ] Prepare presentation slides covering the problem, simulator, learning method, two experiments, key results, and limits. Keep detailed explanations in speaker notes.
- [ ] Document data assumptions, departures from the German setup, missing operating information, synthetic passenger demand, compute limits, and unsuccessful outcomes.
- [ ] Record exact reproduction commands, dependency lock, input hashes, model files, scenario settings, and run indexes. Compile the report and inspect every page and slide before delivery; do not claim successful rendering without checking it.

### Deliverables

- Final comparison tables and figures linked to saved runs.
- A final report and presentation answering both project goals.
- A reproducible package of code/configuration/model locations, input records, and result indexes.
- A clear account of limitations, failed cases, and what remains untested.

### Completion checks

- [ ] Each conclusion is supported by a named comparison and saved result; assumptions are not presented as measured MTA facts.
- [ ] Both the single-line recreation and passenger-transfer extension are addressed, including seven-day and 28-day findings.
- [ ] The report can be rebuilt from saved outputs, and figures match the reported numbers.
- [ ] Final document/slides are rendered and visually checked. No claims of operational safety or deployment readiness are inferred from simulation alone.
- [ ] Remaining incomplete work is explicitly listed; it is not hidden by a polished final report.

---

**Shared rules:** The [technical reference](2026-11-16-mta-rl-technical-reference.md) retains the reviewed simulator rules, model/reward definitions, API contracts, compute limits, and stop conditions. These apply to every stage. This reorganization changes the work structure, not authorization to execute it.
