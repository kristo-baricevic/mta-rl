# Implementation correction against the approved plan

**Later December 3 update:** See the [setup resumption report](../runs/setup_resumption_20261203/REPORT.md). Per-vehicle rates and direct restoration are implemented; the saved calendar inventory covers all seven day types. Historical restoration/calendar limitations below are superseded where noted, but expanded physical inputs, final scenarios and compute/budget gates remain open.

The authority remains the six-stage [implementation plan](2026-11-16-mta-rl-implementation.md) and its [technical reference](2026-11-16-mta-rl-technical-reference.md). This document records conformity and remaining work; it does not replace the experiment or reduce its scope.

The earlier `lg_passenger_rl.py` one-decision holding pilot is **not** the planned transfer experiment. Its duration actions, short episodes, partial journey costs, exhaustive outcome table, and training allowance cannot establish completion of Task 3.4 or Stage 4. Retain its files as development history; exclude its scores from the planned comparisons.

## Stage 1 — Inputs and assumptions

The L baseline inputs remain frozen. The G demonstration still uses two simplified directional tracks, one initially present vehicle per trip, no G terminal reuse, and no F shared-track operation. These are existing demonstration limitations, not newly approved expanded-network inputs. Full-service calendars, vehicle reuse, shared tracks, passenger assumptions, and scenario manifests must pass the original input checks before the expanded study.

## Stage 2 — Physical trains and passengers

`journey_passengers.py` now follows fixed, counted itineraries from original arrival through first-train boarding, the entire incoming ride, alighting, walking, onward boarding/ride, and final alighting. Non-transfer riders use the same engine. Full trains split groups without losing people. Missing a connection preserves the fixed intended trip and allows a later service. Actual physical train callbacks control arrivals and departures; passenger code cannot grant track access.

Tests cover whole-journey time, missed connections, capacity denial, hidden walking draws, and walking/decision/boarding event order. The real L–G integration check retains all 101 supplied passengers, completes their journeys, and gives identical train/passenger outcomes under identical actions with either reward. Those counts are a validation fixture, not measured NYC demand.

## Stage 3 — Learning and evaluation setup

| Written requirement | Corrected implementation and evidence |
|---|---|
| Three actions, every 20 seconds | `PlannedEnvironment`: hold, half speed, permitted speed; actions change physical motion and reject old indices |
| Part 1 individual stops/trip endings | `part=1`: individual required-stop rewards; genuine horizon ends also terminate; collection pauses do not |
| Part 2 continuing physical trains | `part=2`: fixed physical IDs through trip changes and idle periods; all fleet members have transitions and share the fixed fleet denominator |
| Shared reward | `(S + C - 0.1 P - U) / N`, with passenger-minutes integrated from original arrival; successful transfers counted once and unfinished penalty only at true end |
| Shared stop-only comparison | `S/N` with the same observations, actions, physical episodes, scenarios and training entry point |
| Holding limit | 120-second accumulated discretionary holding; mask hold when the limit is reached and the departure is physically clear |
| Public observations | Current/upcoming limits, remaining horizon, finish-period status, load, local prescribed-track tree, eight nearby trains, and three-by-eight transfer slots; padding, ordering and omission counts are explicit |
| No future walking draw | Public walking estimates use separate declared base times; changing a hidden draw leaves observations and masks equal before its physical outcome differs |
| Shared APEX pipeline | `run_training(...)` in `training_pipeline.py` uses the existing learner and asynchronous spawned collectors for both rewards; no offline all-action outcome table |
| Written learner settings | `Config.planned()`: 256/256 hidden units, replay 100,000, batch 256, Adam 0.0001, target copy 2,000 updates, three-step returns, 1,200-second discount half-life, squared TD loss, clipping 10 |
| Collection/update allowance | 5,000 accepted transitions before learning; then one update per 256 additional accepted transitions; beta 0.4 to 1 over the declared budget |
| Actor settings | Written 1/2/4-worker exploration rates; online and target snapshots; 1,000-decision refresh interval; local initial priorities and central priority updates |
| Save/resume | Tested continuing agents, passengers, return buffers, model state, worker buffers, priorities, and quota accounting. Direct physical restoration is implemented; the saved continuation check matches 530 decisions and 10,445 moves without action replay. Current tests include restoration during boarding with unequal per-vehicle rates. |
| Holding arithmetic | Both plan cases pass: leave for one connecting passenger versus 100 aboard; wait for 100 connecting passengers versus one aboard |
| Continuing waiting rule | `PassengerWaitingRule` uses the public observations and the declared boarding rate at each decision; the same two holding cases verify its choices |
| Nominal warm-up | The existing timetable controller advances trains to the declared scoring start; training receives no warm-up stop rewards, and warm-up passengers remain physical but outside the scored cohort |
| Unseen evaluation and full duration | Manifest gates reject partition overlap and prevent the short G demonstration from being labeled a final study; actual full-calendar scenarios remain to be completed |

The three-action schema is `plan_v1`. Historical schemas remain readable only to reproduce previous development artifacts. Their five-action models are not interchangeable with the corrected policy.

The tree contains three levels of prescribed track segments with two branches per node, sorted by segment identity; excess branches are counted. Nearby trains are sorted by distance and vehicle ID. Transfer slots are ordered by scheduled stop then service/platform. These are simulator observations, not a claim that MTA supplies live passenger counts.

The known-action learner check passes under the corrected settings: wait first, then depart. The final-schema check used 600,000 transitions and 2,324 updates in 83.5 seconds; its shorter 100,000-transition check had not learned both choices. These are correctness-check allowances, not a selected MTA training budget. The saved learning curve is under `runs/plan_correction_20261203/known_waiting_final_600k/`.

**Stage 3 is not complete.** Remaining requirements include broad full-day weekday/weekend training scenarios and independent evaluation cases, the warm-up-duration sensitivity check, passenger-heavy compute measurements, final budget/checkpoint-rule freeze, and full expanded-input restart verification. The final-study entry point fails explicitly while these gates and expanded physical inputs remain incomplete. No new final training budget has been selected.

## Stage 4 — Recreation and seven-day comparisons

Not completed by the correction or the old pilot. Run the planned conditions only after the Stage 3 gates pass. Use the shared pipeline, declared full-day training scenarios, matched starting states, and seven-day operation without midnight resets. Preserve both simple controllers and the passenger-aware waiting comparison; do not call a full-speed validation driver the timetable controller.

## Stage 5 — 28-day comparisons

Still required. Do not replace this horizon with short transfer checks. Profile complete passenger-heavy and disruption-heavy operation and verify restart before committing to the final allowance.

## Stage 6 — Results and reproducibility

The correction's artifacts belong under `runs/plan_correction_20261203/`. They are correctness evidence, not evidence that the new RL policy beats a baseline. `frozen/reference_comparison.json` records an exact reproduction of all reference trip, stop, movement, duty and terminal records. The separate frozen archive verifier also passed all 1,193 files.

Current tests are `test_planned_environment.py`, `test_journey_passengers.py`, `test_planned_journey_integration.py`, and `test_training_plan.py`, alongside the existing full suite. The L–G physical integration command is `rtk proxy <python> experiments/validate_planned_lg.py --output-dir <new-directory>`. It checks the same actions under both reward modes; it does not train a model or select a final checkpoint.
