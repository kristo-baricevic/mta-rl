# Build, test, and repair history

This file is the process handoff for the MTA RL experiment. It records how the simulator and test setup were built, what broke, how the fixes were checked, which findings are usable, and what remains. It complements the current-state summary in [README.md](README.md); the proposal-aligned task list remains [the six-stage implementation plan](docs/2026-11-16-mta-rl-implementation.md).

All paths to generated reports and plots below are relative to the project root:

<code>/Users/kristo/Documents/Codex/2026-11-09/you/repos/mta-rl</code>

**Generated results remain local and are not added to the PR.** The <code>runs/</code> directory is about 7.4 GB. Its largest contents are simulation event tables, action histories, intermediate snapshots, and neural-network checkpoints. The generated <code>mta_stage1/physical_results/rl_loop_baseline_24h/</code> is also left local. The README records report and plot paths, and this file records the findings needed to understand them.

## Rules for interpreting the history

- The frozen L-only result is the reference. It is not replaced by a later policy or a debugging change.
- The real timetable and finite fleet are fixed experimental inputs. When a user-approved operating assumption changes, the decision note and input hashes must identify it.
- A test that a code repair works is implementation evidence. It is not a scientific controller comparison.
- The small L–G integration is a demonstration of the transfer component. Its simplified G tracks and fleet do not stand in for the expanded 19-service experiment.
- The one-decision passenger-reward pilot and early five-action DQN runs are historical development tests. The current written design uses <code>plan_v1</code> with three actions, and the pilot results must not be used as final results.
- A simulation with missing background services, incomplete setup, or an early cutoff is diagnostic evidence. It is not the full expanded timetable baseline.
- The latest user instruction was to clear blockers in the test harness before restarting the full expanded baseline. This history does not authorize restarting that run.

## Project and paper background

The project follows Schneider et al., “Intelligent Railway Capacity and Traffic Management Using Multi-Agent Deep Reinforcement Learning,” IEEE ITSC 2024. See [the IEEE record](https://ieeexplore.ieee.org/abstract/document/10919999), the [author-hosted PDF](https://stefanbschneider.github.io/assets/other/marl_itsc2024v2.pdf), and [docs/references.bib](docs/references.bib). The paper's Magdeburg test network has 29 stations, 354 stopping locations, 619 junctions, and 894 bidirectional tracks over 343 km. The MARL system uses local track-tree observations, information about nearby trains, a shared model, individual train agents, discrete speed controls, and the option to choose switch directions. It rewards each reached stop and the final destination. Its APEX DQN setup uses 20-second decisions and 13 million environment steps.

The paper's reported completion rates are 100% vs. 69% on a small dense network; 94% vs. 14% on the larger network without a disruption; and 94% vs. 16% with a blocked track. The paper's “success” measure means that requested stops and destination were reached. It does not mean a run was on time or that passengers benefited.

The MTA reduction changes the control problem in an important way: the L line has no route branches. Passengers can transfer at stations; trains cannot take a transfer to switch tracks. MTA trains follow prescribed, geometry-checked tracks. The initial RL action set therefore controls speed and holding, while the simulator enforces track access, train spacing, and stopping distance. Transfer rewards are a second project objective.

The author-hosted PDF includes an IEEE copyright notice requiring permission for redistribution. The PDF is linked in the project documentation and is not copied into the repository.

## Construction and repair chronology

### 1. Build the L-only simulator and freeze its reference

The first environment was built around the L line, its published train schedule, measured track geometry and station positions, terminal turnbacks, a finite fleet of 25 trains, and storage movements. The team first resolved clear-track travel-time mismatches by tracing distance, speed caps, acceleration, braking, and terminal approach timing. A synthesized near-perfect timetable was not substituted for the published timetable. Missing operating details were treated as explicit model assumptions and calibrated against the available schedule.

The accepted L reference is version 1 under <code>baselines/l-only-nominal-v1-2026-11-22/</code>. It retains the published timetable and finite fleet. It records all 554 trips starting on time, 552 final arrivals within 30 seconds, and all 554 within one minute. The full baseline notes are in <code>mta_stage1/CALIBRATED_BASELINE.md</code>. Its reference files and hashes are treated as immutable.

Known L-specific assumptions include 120 seconds of terminal preparation and a 10 mph assumed 8 Av crossover speed, with 15 mph planned as the comparison case. The MTA's actual crossover speed and terminal operating instructions were not available. The model therefore labels those values as assumptions and does not claim to reproduce signaling rules.

Later work added a common controller interface so timetable, simple rules, and RL can use the same physical environment. The timetable controller was checked against the frozen records. The accepted detailed replay in <code>runs/inwood_storage_review/frozen_L/reference_comparison.json</code> matches all compared trips, station records, movements, protection waits, assignments, terminal/yard waits, and final positions.

### 2. Add passenger movement and transfer handling

Passenger groups were connected to actual train arrival, departure, and boarding events. The engine tracks people waiting, walking, boarding, riding, and getting off. It handles capacity, queue order, group splitting when a train is full, missed connections, later trains, and unfinished people at the run cutoff.

The simple L–G demonstration uses timetable control first. It tests the Lorimer St–Metropolitan Av passenger connection, with trains continuing on their own routes. Eight cases cover walking times, late arrivals, full trains, group splitting, slow boarding, and the delay boarding can impose on a physical train. The eight cases account for the same 14 synthetic passengers throughout; they are test fixtures rather than measured passenger demand. Results and limitations: <code>runs/lg_transfer/REPORT.md</code>; route image: <code>runs/lg_transfer/network.png</code>.

The transfer demonstration intentionally uses simplified G tracks and storage. Later path work corrected G's direction and shared-track assumptions for the expanded study; the old demo remains a component check, not an expanded baseline.

### 3. Implement L-only RL and diagnose weak policies

The first learner used a shared DQN model, stored simulation experience, and decisions every 20 seconds. It could control speed, but the first policy performed much worse than the timetable reference. The saved result showed 256 of 554 final arrivals within one minute and mean lateness around 104 seconds, while all timetable trips arrived within one minute. Action-trace counts suggested trains were choosing to stop or slow down.

The investigation separated real actions from misleading stop counts. Many “stop” requests happened during mandatory station waiting. Motion instrumentation confirmed that selected speed settings reached physical motion, subject to acceleration, braking, stops, and track protection. Shared schedule rules can erase earlier arrival differences before the last station, so final-arrival equality alone hides intermediate differences. The action-audit report and example are in <code>runs/dqn_action_audit/REPORT.md</code> and <code>runs/dqn_action_audit/station_example.png</code>.

Training coverage was increased to include the complete available pre-scoring period. A second development model changed only the discount from 0.99 to 0.95. Its final lateness values matched the timetable controller in that deterministic comparison, but it still had 23 late first departures (mean 1.19 seconds, maximum 50 seconds), more summed rolling-mainline stopped time, and intermediate arrival differences. This was not a final result or proof of equivalent control. Exact figures: <code>runs/dqn_training_revision/REPORT.md</code> and <code>runs/dqn_training_revision/comparison.png</code>.

The current learner includes Double DQN target selection/evaluation, a target-network copy, dueling value and action-advantage outputs, prioritized experience replay, and three-step rewards. APEX is the distributed collector/learner arrangement; it does not mean one separate network for every train. The MTA implementation uses a shared model and individual train observations/actions.

### 4. Add controlled disruptions, continuous L runs, and recovery checks

Small stop-order and missed-departure cases were added to the L learner and evaluator. The East 105 St missed-departure case is included. The controlled-disruption comparison produced only small differences between the timetable and RL means for its small matched case set. It had a single training seed and a limited set of perturbations, so it remains development evidence. Report/plot: <code>runs/controlled_disruptions_v2/REPORT.md</code>, <code>runs/controlled_disruptions_v2/performance.png</code>.

Random L disruption development runs use a piecewise-constant Poisson arrival model for track-entry restrictions and distance-exposure thresholds for vehicle failures. These are declared scenario-generation settings, not measured MTA event rates. The seven-day L timetable run completed 3,714 trips continuously with the same 25 trains. Trains, passengers, and track state were not reset at midnight. The run is a continuous timetable check, not the final seven-day RL comparison.

Three independent 100,000-transition learner runs completed 554/554 trips in nominal-day evaluation, with 553/554 within one minute. A 1/2/4-worker profile and an asynchronous fixed-budget collector comparison were also completed. Asynchronous collection lets the learner continue while workers return independent batches. The checkpoints preserve pending transitions and accepted-example accounting. Direct simulator-state restore was later implemented; older reports that say it only replays actions are superseded by <code>runs/setup_resumption_20261203/REPORT.md</code> and the corresponding current tests.

Key local evidence:

- Seven-day, random-event, independent-seed, worker-profile, and restart checks: <code>runs/l_reliability/REPORT.md</code>; figure: <code>runs/l_reliability/reliability.png</code>.
- Synchronous/asynchronous comparison: <code>runs/async_collection/REPORT.md</code>; figure: <code>runs/async_collection/comparison.png</code>.
- Controlled stops: <code>runs/controlled_disruptions_v2/REPORT.md</code>.

### 5. Correct the transfer-RL implementation to match the written plan

The first passenger-reward RL work was a one-decision holding pilot with a short horizon and a small fixed outcome table. Its simple waiting rule outperformed the learner in the test cases. Review against the proposal found that this did not meet the planned experiment. It was preserved as development history, not treated as the planned transfer study.

The corrected implementation uses three choices every 20 seconds: hold, half permitted speed, or permitted speed. It counts complete planned passenger journeys and successful transfers, shares the same learner pipeline between passenger and stop-only rewards, and keeps a physical train present across successive trips and idle periods. It includes a public-observation waiting rule and a 120-second limit on discretionary holds. The reward and observation schema are documented in <code>docs/2026-12-03-plan-conformance.md</code> and <code>experiments/TRANSFER_HOLDING_PSEUDOCODE.md</code>.

Checks include complete passenger-journey accounting, matched outcomes under both reward calculations for identical actions, the two key hold tradeoffs, and a known-answer learning task where the learner must wait before departing. The 600,000-transition known-answer curve checks that the learner can learn that choice; it does not determine the MTA training budget. Report and local curves: <code>runs/plan_correction_20261203/REPORT.md</code>, <code>runs/plan_correction_20261203/known_waiting_final_600k/learning_curve.png</code>.

### 6. Prepare the 19-service input set and match passenger demand to it

The experiment now includes L and 18 passenger-connected services. The input work distinguishes measured platform lengths, named-track crosswalks, geometric paths, and approved fallback assumptions. All 219 connecting-service stopping patterns have prescribed paths. A separate audit checks those paths against 36,688 trips in the saved seven-day timetable.

The source demand contains 10,671,532 origin-destination rows across 168 weekday/hour partitions. The November 16 generator created 3,480,497 people from an expected 3,484,591.2669 in-scope weekday passengers. The approved route-selection rule chooses the earliest scheduled arrival through the same 19 services, allowing multiple transfers, and retains nominal journeys no longer than two hours. It selects 3,464,162 people; the other 16,335 are preserved in separate exclusion files with explicit reasons. The rule does not drop passengers because they later miss a train or remain unfinished.

The approved expanded vehicle classes, passenger capacities/rates, acceleration/braking ranges, platform fallbacks, walking assumptions, platform fit, and terminal berth logic are in the dated decisions and JSON files referenced in <code>README.md</code>. These values are research assumptions, not MTA operating specifications. The seven-day calendar inventory exists, but later-date demand partitions, final scenario manifests, and the final budget are not yet complete.

Local input reports:

- Measurement and prescribed-path audit: <code>runs/expanded_physical_approved_20261203/REPORT.md</code>.
- Demand rule and counts: <code>runs/scoped_demand_20261203/REPORT.md</code>.
- Earlier missing-journey investigation, superseded by the approved eligibility rule: <code>runs/missing_journeys_20261203/REPORT.md</code>.
- Setup status at the time: <code>runs/expanded_setup_20261203/CONTINUATION.md</code> and <code>runs/setup_resumption_20261203/REPORT.md</code>.
- Maps: <code>mta_stage1/maps/expanded_service_routes.pdf</code>, <code>mta_stage1/maps/platform_evidence.pdf</code>, and <code>mta_stage1/maps/terminal_review.pdf</code>.

### 7. Repair expanded fleet and terminal traffic

When the expanded timetable first ran, the main issue was not the passenger transfer engine. Physical path, initial parking, fleet assignment, and terminal movement choices created blockages and long queues. The work traced waiting trains to their blockers instead of changing the real timetable or adding trains.

The first repair group corrected wrong-direction paths, five initial parking positions that blocked earlier departures, local reversal reservations, safe approach movement before a terminal, and protection at a parked train on a junction boundary. At the matched four-hour cutoff, the number of overdue trips fell from 38 to one; this was a partial-day, no-passenger diagnostic and still had large delays. It was not accepted as full-network feasibility. Details and causal counts are in <code>runs/expanded_fleet_20261203/OVERDUE_REPORT.md</code>.

Subsequent bounded runs corrected yard timing and a physical-arrival event-boundary defect. The 4.5-hour diagnostic completed all 184 trips due, with 172 arriving within one minute and no final-arrival regressions in its matched comparison. This work did not change the published timetable, finite fleet, prescribed paths, or frozen L reference. Details: <code>runs/yard_timing_20261204/REPORT.md</code> and <code>runs/one_line_timing_20261204/REPORT.md</code>.

The later expanded full-day attempt found circular waits and a six-train 4/5 blockage. The investigation showed two distinct causes:

1. A waiting request could lose its order because active approaches and pending departures were admitted in separate passes. Newer requests could repeatedly take a shared destination first.
2. Some collinear, separate running tracks were grouped into one broad crossover lock. That prevented straight movements on independent tracks from progressing.

The repair preserves older request order, permits a train physically ahead to clear a waiting train's path, limits locks to the tracks actually used by straight movements, and retains exclusive protection for actual crossovers and uncertain contacts. The original seven blocking pairs pass, and a six-train local replay clears in 651.03 seconds. The full suite at that checkpoint had 571 passes. The repaired full-network version has **not** completed a full-day result. See <code>runs/blocking_repairs_20261204/MERGE_LOCK_REPAIR.md</code> and <code>runs/blocking_repairs_20261204/REPORT.md</code>.

### 8. Investigate the Inwood 2:04 terminal decision

The user's question was whether to turn the arriving A train directly at Inwood or send it through storage, and which choice lets the next inbound train enter sooner. The focused test compares those two options in a paired five-minute replay using the full 518-train fleet, then checks the actual next-train platform entry and arrival against the predicted times.

At the 2:04 case, the direct turn permits the next inbound train to enter at 1794769871.7695; the storage option permits entry at 1794769895.8967. Direct turn is 24.127 seconds earlier. The next train arrives 24.127 seconds earlier as well. Both paths pass the recorded safety checks. The case data is <code>runs/inwood_storage_review/two_pm_case.json</code>; the replay source is <code>runs/inwood_storage_review/five_minute_replay.py</code>; the small check is <code>runs/inwood_storage_review/test_two_pm_case.py</code>.

The saved all-train run reports a same-cutoff change from 1,921 completed / 72 overdue to 1,934 completed / 59 overdue. It also reports zero occupancy, unprotected-body, motion-bound, stopping-distance, or speed errors. The run is explicitly diagnostic: <code>simulation_setup_complete=false</code>, <code>background_services_included=false</code>, and no train program had finished its full simulation plan at the cutoff. It predates a network-wide result for the newest direct-turn-versus-storage planner. Do not call it a full expanded baseline.

The accepted frozen L comparison in <code>runs/inwood_storage_review/frozen_L/reference_comparison.json</code> remains exact. The current next task is to finish the test-harness and terminal movement checks the user identified, then seek an expanded baseline only after that gate is clear.

## Test procedure

### Reproducible setup

The package declares Python 3.14. The learner lock adds PyTorch while leaving the original simulator lock separate. A fresh environment is:

    rtk proxy python3.14 -m venv .venv
    rtk proxy .venv/bin/python -m pip install -r mta_stage1/requirements-learner.lock

Use a new output path for each run. Never point a development command at the frozen reference directory.

### Checks used in this project

1. **Unit and integration tests:** physical motion, acceleration/braking, full-train track occupancy, stopping-distance protection, merges, terminal turns, finite parking, vehicle reuse, timetable events, passenger conservation, walks, capacity, boarding, missed connections, reward arithmetic, model actions, collector messages, checkpoints, and restoration.
2. **Small reproducible physical cases:** one train, two trains, dense busy sequences, terminal turnaround pairs, and saved multi-train blocking chains. Each case records the train positions, pending movement, resource owner, and clock when blocked.
3. **Matched controller simulations:** use the same timetable, fleet, start state, demand, and incident draws. Evaluate policies without training or exploration. Compare trip and passenger outcomes, intermediate stations, train spacing, queues, and safety audits.
4. **Frozen L replay:** run the timetable controller into a new directory, compare its detailed outputs to <code>mta_stage1/physical_results/calibrated_service_24h</code>, and verify the freeze manifest. Exact comparison includes trips, stops, movements, protection waits, duties, terminal/yard waits, and final state.
5. **Long runs:** keep train, passenger, incident, and queue state alive through midnight. A timetable-only continuous week and an RL seven-/28-day final experiment are separate tasks.
6. **Test-result accounting:** every experiment stores code/input hashes, design settings, requested scenarios, completed/incomplete status, and traces. A partial run stays labeled partial; missing service outcomes are not removed from the report.

Recorded test totals are from different checkpoints. They are not additive:

| Checkpoint | Recorded result | Evidence path |
| --- | --- | --- |
| Frozen L v1 release | 124 tests at original freeze | <code>baselines/l-only-nominal-v1-2026-11-22/freeze.json</code> |
| Expanded input/path work | 481 tests after source-label correction | <code>runs/expanded_physical_approved_20261203/tests_final.xml</code> |
| Demand scope correction | 464 passed, one time-sensitive collector test failed in the concurrent run; the isolated check later passed | <code>runs/scoped_demand_20261203/REPORT.md</code> |
| Corrected transfer-plan contract | 342 tests, plus integration and known-answer checks | <code>runs/plan_correction_20261203/REPORT.md</code> |
| Yard/terminal timing | 545 tests, followed by a focused 26-test motion/coordination batch | <code>runs/one_line_timing_20261204/REPORT.md</code> |
| Merge-order and crossover-lock repair | 571 full-suite tests; 35 focused coordination/protection tests; seven of seven original pairs; six-train replay | <code>runs/blocking_repairs_20261204/MERGE_LOCK_REPAIR.md</code> |
| Latest Inwood focused case | 2:04 paired comparison passed; both physical audits passed; final full-suite rerun is not recorded | <code>runs/inwood_storage_review/two_pm_case.json</code> |

The difference between checkpoint counts is expected because new tests were added over time and some reports record focused follow-up batches separately. The final full repository suite was not rerun after the newest Inwood change; retain this limitation in the PR and later reports.

## Results index for the next report writer

Read the local reports in this order. They contain per-case details, assumptions, comparison rules, caveats, and plot paths.

1. L reference and controller foundations: <code>mta_stage1/CALIBRATED_BASELINE.md</code>, <code>runs/l_reliability/REPORT.md</code>, <code>runs/async_collection/REPORT.md</code>.
2. L-only RL and its limits: <code>runs/dqn_full_day_evaluation/REPORT.md</code>, <code>runs/dqn_training_revision/REPORT.md</code>, <code>runs/dqn_action_audit/REPORT.md</code>, <code>runs/controlled_disruptions_v2/REPORT.md</code>.
3. Passenger movement and transfer checks: <code>runs/lg_transfer/REPORT.md</code>, <code>runs/lg_passenger_rl_v2/REPORT.md</code>, <code>runs/plan_correction_20261203/REPORT.md</code>.
4. Expanded demand and physical input choices: <code>runs/scoped_demand_20261203/REPORT.md</code>, <code>runs/expanded_physical_approved_20261203/REPORT.md</code>, <code>runs/expanded_setup_20261203/CONTINUATION.md</code>, <code>runs/setup_resumption_20261203/REPORT.md</code>.
5. Expanded fleet and repairs: <code>runs/expanded_fleet_20261203/OVERDUE_REPORT.md</code>, <code>runs/yard_timing_20261204/REPORT.md</code>, <code>runs/one_line_timing_20261204/REPORT.md</code>, <code>runs/blocking_chains_20261204/REPORT.md</code>, <code>runs/blocking_repairs_20261204/MERGE_LOCK_REPAIR.md</code>, <code>runs/inwood_storage_review/two_pm_case.json</code>.

Important local plot paths:

- <code>runs/l_reliability/reliability.png</code>
- <code>runs/async_collection/comparison.png</code>
- <code>runs/dqn_full_day_evaluation/performance.png</code>
- <code>runs/dqn_training_revision/comparison.png</code>
- <code>runs/dqn_action_audit/station_example.png</code>
- <code>runs/controlled_disruptions_v2/performance.png</code>
- <code>runs/lg_transfer/network.png</code>
- <code>runs/lg_passenger_rl_v2/comparison.png</code>
- <code>runs/plan_correction_20261203/known_waiting_final_600k/learning_curve.png</code>

## Decisions to preserve

- Do not change the project goals or replace the written six-stage plan.
- Do not alter the frozen L timetable, finite L fleet, or frozen reference files.
- Do not let a passenger transfer create a train track connection.
- Keep the approved 19-service scope, multiple-transfer route rule, and declared passenger-selection rule.
- Keep user-approved assumptions labeled as assumptions. Seek a user decision before replacing an experimental assumption or changing study scope.
- Do not report an implementation repair or a small component check as an RL performance result.
- Keep incomplete, invalid, and failed experiments in the history with a reason. Do not select results by dropping late or unfinished trains/passengers.

## Immediate work queue

1. Continue the test-harness review from the current saved state; do not start a new full expanded baseline yet.
2. Verify the exact terminal and storage paths used in the 2:04 comparison, including train continuity, next-train entry time, and all conflicts along the paths. Add similarly small saved-state cases for any unresolved terminal queue or reservation.
3. Confirm that each check can detect its prior failure: missing resource ownership, stale reservation, opposing movement, wrong merge order, and shared-track lock that is broader than the geometry.
4. Finish an end-to-end harness check over the accepted timetable, complete 518-train fleet assignment, operating assumptions, all shared-track traffic, and passenger inputs. Preserve the frozen L comparison.
5. When the test-harness gate is clear, run the expanded timetable baseline from the agreed start. Monitor delayed trips and blocking chains as the run proceeds and preserve the unmodified manifest and trace.
6. Continue Stage 1–3 inputs and compute work in plan order. Then freeze final model budgets and test manifests before Stage 4.
7. Run and report the actual seven- and 28-day comparisons only under their plan definitions.
