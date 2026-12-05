# MTA rail reinforcement-learning project

## Handoff snapshot — December 5, 2026

This repository is a research simulator and an implementation of the six-stage project plan. The work has two project goals:

1. Recreate the main approach from Deutsche Bahn's railway multi-agent reinforcement-learning paper on a single MTA line, the L.
2. Expand the study to passenger transfers across the L and the services connected to it.

The project is **not ready for final model training or the seven- and 28-day comparisons**. The L-only timetable reference is frozen and repeatedly reproduced. The passenger engine, learning infrastructure, and most expanded-service inputs are implemented. Full-network train movements still need their test harness cleared and a complete expanded timetable run. The latest Inwood result below is a focused diagnostic, not a completed baseline.

Start with this file, then read [PROCESS_README.md](PROCESS_README.md). The controlling plan and technical definitions are [the six-stage implementation plan](docs/2026-11-16-mta-rl-implementation.md), [the technical reference](docs/2026-11-16-mta-rl-technical-reference.md), and [the conformance record](docs/2026-12-03-plan-conformance.md).

**Generated experiment runs and plots stay on the project machine, outside the PR.** Paths below are relative to this repository root:

<code>/Users/kristo/Documents/Codex/2026-11-09/you/repos/mta-rl</code>

The complete local <code>runs/</code> tree is about 7.4 GB. It contains large event tables, action traces, intermediate simulator states, and learner checkpoints. The generated <code>mta_stage1/physical_results/rl_loop_baseline_24h/</code> also remains local. This handoff records the findings and the paths to the evidence. It does not copy those generated outputs into Git.

## The study we are trying to recreate

The reference paper is S. Schneider et al., “Intelligent Railway Capacity and Traffic Management Using Multi-Agent Deep Reinforcement Learning,” IEEE ITSC 2024, DOI [10.1109/ITSC58415.2024.10919999](https://doi.org/10.1109/ITSC58415.2024.10919999). The [IEEE record](https://ieeexplore.ieee.org/abstract/document/10919999) and the [author-hosted paper PDF](https://stefanbschneider.github.io/assets/other/marl_itsc2024v2.pdf) are the source. The author-hosted PDF carries an IEEE notice requiring permission for redistribution. It is therefore linked, not copied into this repository. The BibTeX entry is in [docs/references.bib](docs/references.bib).

The German study uses a microscopic Magdeburg railway simulation: 29 stations, 354 stopping locations, 619 junctions, 894 bidirectional tracks, and 343 km of track. Each train acts as an agent. Agents use local track-tree observations, nearby-train information, a shared neural-network policy, discrete speed settings, and track-switch choices. The reward is +1 for each requested stop reached and +1 at the destination. The paper uses APEX DQN and makes a decision every 20 seconds. Its training budget is 13 million environment steps, about 72 hours on a 45-CPU AWS cluster with up to 115 GB of RAM.

The paper reports **completion of requested train runs**, not on-time performance or passenger benefits. A run counts as complete after its requested stops and destination are reached.

| Paper scenario | MARL | Greedy |
| --- | ---: | ---: |
| Small, dense network | 100% | 69% |
| Larger network, no disruption | 94% | 14% |
| Larger network, disrupted track | 94% | 16% |
| Scaling case, 19 trains | 100% | 32% |
| Scaling case, 41 trains | 99% | 10% |

The greedy controller runs at maximum allowed speed and chooses an available route at random. The paper's network has junctions and real route choices. The L corridor does not have those branches. In our MTA simulator, train routes are fixed by the timetable and checked track geometry. Passenger connections do not let trains change tracks. The MTA work tests the transferable parts of the method—train-level decisions, shared learning, speed/holding control, coordination through the simulator, and disruption response—while measuring transfers separately.

## Current simulator and study scope

### Two networks

**L-only reference:** 25 physical trains, 24 L-line stations, and the published November timetable. Trains move on prescribed tracks, obey spacing and stopping-distance checks, turn at terminals, use finite storage, and carry their vehicle assignments forward. The frozen reference contains no passenger population and no trained policy.

**Expanded transfer network:** L plus the 18 services connected to it by passenger transfers: A, C, E, F, M, G, J, Z, N, Q, R, W, and 1 through 6. The expanded route set therefore has 19 services including L. Passengers walk between platforms; trains move only on their own prescribed physical tracks. The service map is <code>mta_stage1/maps/expanded_service_routes.pdf</code> and <code>mta_stage1/maps/expanded_service_routes.png</code>. The L transfer map is <code>mta_stage1/maps/l_line_and_transfers.pdf</code>.

![L line and passenger connections](mta_stage1/maps/l_line_and_transfers.png)

The expanded physical paths currently cover all 219 connecting-service stopping patterns and match them to 36,688 trips in the saved seven-day timetable. The paths are prescribed inputs. The RL model does not route trains through passenger-transfer links.

### Simulator and controllers

The physical simulator advances train motion, station stops, terminal reversals, empty movements, storage, track occupancy, and passenger boarding/alighting. A train cannot enter protected track space unless its full body and stopping distance are covered. Expanded movement conflicts and reservations are coordinated across trains. The safety checks are simulation checks, not an MTA signaling model or a safety certification.

The timetable controller is the reference controller. A second simple controller, a waiting-rule controller, and RL policies use the same physical environment and allowed information for their comparisons. The L timetable reference remains unchanged and has its own saved hashes and result files.

### RL method and the current action/reward contract

The implementation uses APEX-style distributed DQN: collector processes generate experience, a central learner updates a shared policy, and prioritized replay samples transitions with larger learning errors more often. The network uses Double DQN targets, a target-network copy, a dueling value/advantage head, and three-step returns. The target network estimates future value; it does not choose or operate the trains. The paper also describes one shared network controlling individual trains.

The current plan-corrected action schema is <code>plan_v1</code>, with decisions every 20 seconds:

1. Hold, if a hold is still permitted.
2. Run at half the current permitted speed.
3. Run at the current permitted speed.

The safety layer still determines whether a requested action can be carried out. Older five-action policies belong to earlier development work; they are not interchangeable with <code>plan_v1</code>.

For the planned transfer comparison, every train policy receives the same observations and physical episodes. The stop-only reward is S/N. The passenger reward is (S + C - 0.1P - U)/N, where S is the number of required stops reached, C is successful planned transfers, P is passenger-minutes accumulated, U is the unfinished-passenger penalty, and N is the fixed fleet size. The planned holding limit is 120 seconds of discretionary delay. These are the written development settings; final training budgets and scenario manifests have not been frozen.

In Part 1, train episodes end after their requested trip. In Part 2, a physical train remains the same learner-controlled unit through later trips and idle periods. The train is not removed from service when one trip ends.

### Passenger demand and transfer rules

Passenger itineraries are selected before comparisons. The approved route rule chooses the earliest scheduled arrival using direct travel or multiple transfers among the same 19 services. The selected itinerary remains fixed when controllers are compared.

For the first prepared date, November 16, the source population has 3,480,497 generated passengers. The approved two-hour nominal-journey eligibility rule selects **3,464,162 (99.53%)** for the experiment. The other 16,335 are separately preserved with reasons: 4,408 lack a selected outgoing service at their origin; 9,598 have no scheduled journey inside the two-hour allowance; and 2,329 have a scheduled journey longer than two hours. This is a pre-experiment population rule. Once selected, a passenger remains counted if delayed, denied boarding, or unfinished.

Default walking between different platforms is 270 seconds, with 180- and 360-second comparisons. A same-platform change is zero. Walking begins from actual passenger arrival/alighting events in integrated runs. Boarding, train capacity, group splitting, missed connections, and actual physical departure times are modeled.

The complete demand and input decisions are documented in <code>docs/2026-12-03-passenger-demand-scope.md</code>, <code>docs/2026-12-03-passenger-route-choice-decision.md</code>, <code>docs/2026-12-03-walking-and-platform-corrections.md</code>, and the selected-date report at <code>runs/scoped_demand_20261203/REPORT.md</code>.

## Inputs and assumptions

Separate source measurements from assumptions in every report. Approved assumptions are recorded in configuration and dated decision documents.

### L-only settings

- The November timetable and finite 25-train L fleet are fixed.
- The terminal-preparation allowance is 120 seconds.
- The 8 Av crossover uses an assumed 10 mph limit, with 15 mph as the planned sensitivity case. The actual MTA crossover limit and terminal instructions have not been obtained; a records request was drafted.
- These values are working simulator assumptions. They are not measured MTA limits or operating instructions.
- The L baseline's detailed inputs and limitations are in <code>mta_stage1/CALIBRATED_BASELINE.md</code> and <code>baselines/l-only-nominal-v1-2026-11-22/freeze.json</code>.

### Expanded-service settings

The approved research profiles are in <code>mta_stage1/configs/expanded_operating_assumptions.json</code>. They define four synthetic vehicle classes, with ranges for sensitivity analysis:

| Class | Services | Length / cars | Assumed capacity | Boarding / alighting |
| --- | --- | --- | ---: | ---: |
| A_10 | 1–6 | 155.448 m / 10 | 1,100 | 15 / 20 people/s |
| B_10 | A, E, F, N, Q, R, W | 182.880 m / 10 | 1,450 | 15 / 20 people/s |
| B_8 | C, J, M, Z | 146.304 m / 8 | 1,160 | 12 / 16 people/s |
| B_5 | G | 91.440 m / 5 | 725 | 7.5 / 10 people/s |

The class lengths, car counts, boarding rates, acceleration (1.0 m/s²), and braking (1.1 m/s²) are research approximations. Capacity is based on the CEQR per-car scheduling-load guideline and is used as an assumed boarding cap. The exact ranges and source labels live in the config; do not relabel these values as measured train specifications.

Other approved assumptions include fallback platform lengths by track family; a shortest continuous compatible path through prescribed stops; reversals only at listed terminals, relays, or storage with the full train clear; non-overlapping finite storage positions; and earliest-available compatible fleet assignment. At platform stops, the door-open portion of the train must fit, while physical occupancy and capacity still apply to the full train. The 2.5 m end allowance and the five-car opening rule at 145 St on the 3 are documented assumptions.

The input decisions are in <code>docs/2026-12-03-expanded-physical-gap-assumptions.md</code>, <code>docs/2026-12-03-expanded-operating-assumptions-proposal.md</code>, <code>docs/2026-12-03-terminal-berth-correction.md</code>, and <code>mta_stage1/configs/expanded_physical_assumptions.json</code>. The finite expanded fleet has 518 modeled trains: 493 connecting-service trains and the unchanged 25-train L fleet.

## Frozen L timetable result

The accepted L-only timetable baseline is the project's stable reference. The latest detailed replay under <code>runs/inwood_storage_review/frozen_L/reference_comparison.json</code> is an exact match to the frozen 24-hour result:

| Measure | Frozen result |
| --- | ---: |
| Requested and completed trips | 554 / 554 |
| First departures on time | 554 / 554 |
| Final arrivals within 30 seconds | 552 / 554 |
| Final arrivals within one minute | 554 / 554 |
| Mean final lateness | 0.416 seconds |
| Worst final lateness | 49.434 seconds |
| Exact compared trip, stop, movement, and protection-wait records | 554, 22,645, 22,945, 22,945 |

The prior frozen release also includes a continuous 48-hour run and a half-second motion-step check. Never overwrite its reference outputs. New work should use new output directories and compare against the saved manifest.

## Results to date

### L-only reliability and disruption checks

The continuous seven-day timetable check completed all 3,714 trips without resetting trains or queues overnight. Mean final lateness was 0.367 seconds; the maximum was 49.434 seconds. The random-event development run used four distance-based train failures and three track-entry closures, and completed all 554 scored trips. Its mean final lateness was 0.996 seconds versus 0.619 seconds in its matched zero-event mode. The event rates and exposure settings were demonstration assumptions, not MTA incident-rate estimates.

Three independent 100,000-transition learner runs each completed 554/554 trips; 553/554 were within one minute. This supports repeatability of completion in that limited test, not convergence or superiority over timetable control.

Asynchronous collection was compared with synchronous collection at a fixed budget of 100,000 examples and four workers: 46.75 seconds versus 51.39 seconds in these single runs (2,139 versus 1,946 examples per second, with estimated peak memory 2.86 versus 3.35 GB). This is a systems check, not a repeated benchmark or proof of better learning. Saving/resuming a four-worker run accounted for all outstanding examples; direct physical-state restoration was later implemented and checked. The one/two/four-worker synchronous L-only profile measured 1,189/1,663/2,088 examples per second, 2,105/2,921/3,621 summed simulated seconds per wall-clock second, and 1.37/2.30/4.23 GB conservative peak memory. The expanded passenger-heavy compute profile remains open.

### L-only RL development, not a final result

The initial DQN evaluation was worse than the timetable controller. Extending training coverage and changing the discount factor made one deterministic full-day development comparison match the timetable controller's final-arrival lateness values, yet the action traces still differed: intermediate arrivals and mainline stopped time did not match. An audit confirmed the model's speed choices actually changed physical motion; shared scheduled-departure and terminal rules can erase timing differences by a trip's end. This did not establish RL improvement.

The later controlled-disruption check trained on the East 105 St missed-departure case and evaluated a few matched stop scenarios. Across its cases, the RL mean station lateness was within 0.017–0.031 seconds of the timetable controller, with no unfinished stops. One seed and a handful of deliberately controlled cases are development evidence only. The current L-only RL work has not produced a final selected policy.

### Passenger transfer demonstrations

The L–G timetable demonstration has eight constructed cases with 14 people. All 14 reach their destinations in every case. Tests cover 3/4.5/6-minute walks, late arrival, full receiving trains, group splitting, slow boarding, and a train departure delayed by actual boarding. In the slow-boarding case, the 8-person group takes 80 seconds to board and the train leaves 47 seconds behind schedule. The G corridor uses simplified tracks, vehicles, terminal/staging movements, and assumed capacity; it is a component demonstration, not the expanded 19-service experiment.

The earlier one-decision RL holding pilot found that a simple waiting rule saved 17.66 passenger-minutes per case on average; three RL training runs saved 10.58, 12.93, and 11.70. This pilot used a small fixed set of outcomes and does not meet the written experiment plan. It is retained as development history and must not be reported as the planned transfer-RL comparison.

The corrected plan uses the three-action <code>plan_v1</code> schema, whole passenger journeys, fixed train episodes, the shared APEX entry point, and both stop-only and passenger rewards. The known-answer learner chose “wait, then depart”; integration checks passed. This is validation of reward/control wiring, not trained MTA performance.

### Expanded-service setup and terminal diagnostics

- All 219 connecting-service stopping patterns have prescribed paths and match 36,688 trips in the seven-day timetable. 1,373 selected service/platform/track records use existing measurements, 13 use the shortest conflicting measurement where every reported value fits, and 268 use an explicitly labeled nominal platform fallback. Track-name aliases and source mismatches are documented.
- Passenger demand for November 16 is selected and audited as above. Later dates and the complete final evaluation manifests still need to be completed.
- The accepted finite fleet has 518 trains, including the 25 frozen L trains. Train assignments, terminal and storage paths, and parking are part of the model; no unlimited vehicles or overnight reset is permitted.
- Earlier expanded diagnostics exposed wrong-direction paths, conflicting initial parking, terminal reversal conflicts, lost merge order, and crossover locks that treated independent parallel running tracks as one resource. Repairs preserved the real timetable, finite fleet, prescribed passenger paths, and frozen L reference.
- At a matched four-hour cutoff, correcting the original expanded blocking chains moved from 91/129 trips complete with 38 overdue to 128/129 complete with one overdue. This was a diagnostic with no passenger load or background shared-track traffic. It did not establish full-day feasibility.
- The later merge-order and track-lock repair passed the seven original blocking-pair cases and a six-train replay. The six trains clear their blocked legs within 651.03 simulated seconds; all physical checks passed. The recorded full test suite at that checkpoint passed 571 tests.
- The latest focused 2:04 Inwood comparison evaluates when the next northbound A train can enter after a direct terminal turn versus sending the leader to storage. In the paired 518-train replay, direct turn allowed entry 24.127 seconds earlier and the next arrival was also 24.127 seconds earlier. Both paired runs passed their safety checks. Results: <code>runs/inwood_storage_review/two_pm_case.json</code>; harness: <code>runs/inwood_storage_review/test_two_pm_case.py</code>.
- The saved all-train diagnostic at the same cutoff improved from 1,921 completed / 72 overdue to 1,934 completed / 59 overdue. It has 518 vehicles and no occupancy, body-coverage, motion-bound, stopping-distance, or speed errors. Its run report explicitly says <code>simulation_setup_complete=false</code> and <code>background_services_included=false</code>. It is not a completed full-day baseline, and it predates a final network-level verification of the latest Inwood decision rule.

## Six-stage plan status

The stage names below follow the proposal and implementation plan. Do not skip ahead because a small demonstration passed.

| Stage | Status | Work still required |
| --- | --- | --- |
| 1. Validate maps, schedules, walking links, passenger assumptions | In progress | L inputs are frozen; complete all-date expanded passenger inputs and finalized scenario manifests. Keep source facts separate from approved assumptions. |
| 2. Build/check simulator and simple train-control methods | L portion complete; expanded portion in progress | Clear terminal/storage movement and test-harness issues; validate all 19 services together with fleet, track conflicts, boarding, and passengers; then finish a full expanded timetable baseline. |
| 3. Verify learning, disruptions, long-running state, and compute | L development infrastructure substantially checked; final setup incomplete | Complete full-calendar training/evaluation scenarios, warm-up checks, expanded passenger-heavy runtime/memory/storage profiling, restart checks on full inputs, and freeze budgets/checkpoint rules. |
| 4. Train models and run seven-day comparisons | Not complete | After Stages 1–3 gates pass, train planned conditions and run seven continuous days with matched scenarios and no overnight resets. |
| 5. Run 28-day tests and disruption variations | Not complete | Use frozen models and independent scenario streams; report weekly service, passenger outcomes, queues, recovery, and resource use. |
| 6. Analyze and report | Not complete | Build the final comparison from completed, valid runs. Include unsuccessful runs and limitations. |

The user's current instruction is to finish clearing the simulator and test-harness blockers before restarting the expanded full-day baseline. The 2:04 test is complete; the full expanded baseline has not been restarted after it.

## Test and reproduction entry points

Use Python 3.14 and the pinned learner dependencies from <code>mta_stage1/requirements-learner.lock</code>. The working virtual environment is local and is not committed.

From the repository root, a new checkout can be prepared with:

    rtk proxy python3.14 -m venv .venv
    rtk proxy .venv/bin/python -m pip install -r mta_stage1/requirements-learner.lock

The recorded full-suite command is:

    rtk proxy .venv/bin/python -m pytest mta_stage1/tests -q

Useful focused checks include:

    rtk proxy .venv/bin/python experiments/validate_planned_lg.py --output-dir runs/NEW_NAME
    rtk proxy .venv/bin/python experiments/run_controller_interface.py timetable --output-dir runs/NEW_NAME
    rtk proxy .venv/bin/python runs/inwood_storage_review/test_two_pm_case.py

Create a new output directory each time; the experiment scripts refuse to overwrite results. The last **full repository suite** recorded after the merge/lock repair had 571 passes. The later targeted Inwood comparison passed and the L frozen comparison is exact. The full suite was not rerun after that latest targeted Inwood work, so do not describe 571 as a fresh post-Inwood suite.

## Local plots and reports

The following figures and reports are present locally. They are deliberately not committed with this PR; this list preserves their locations.

| Topic | Local report | Local plot(s) |
| --- | --- | --- |
| Frozen L baseline and operating limits | <code>mta_stage1/CALIBRATED_BASELINE.md</code> | <code>mta_stage1/maps/l_operating_movements.png</code> |
| DQN full-day development evaluation | <code>runs/dqn_full_day_evaluation/REPORT.md</code> | <code>runs/dqn_full_day_evaluation/performance.png</code> |
| DQN training revision | <code>runs/dqn_training_revision/REPORT.md</code> | <code>runs/dqn_training_revision/comparison.png</code> |
| Intermediate-station action audit | <code>runs/dqn_action_audit/REPORT.md</code> | <code>runs/dqn_action_audit/station_example.png</code> |
| L-only disruptions | <code>runs/controlled_disruptions_v2/REPORT.md</code> | <code>runs/controlled_disruptions_v2/performance.png</code> |
| L-only reliability and worker scaling | <code>runs/l_reliability/REPORT.md</code> | <code>runs/l_reliability/reliability.png</code> |
| Synchronous/asynchronous collectors | <code>runs/async_collection/REPORT.md</code> | <code>runs/async_collection/comparison.png</code> |
| L–G timetable transfer demonstration | <code>runs/lg_transfer/REPORT.md</code> | <code>runs/lg_transfer/network.png</code> |
| Early L–G RL holding pilot | <code>runs/lg_passenger_rl_v2/REPORT.md</code> | <code>runs/lg_passenger_rl_v2/comparison.png</code> |
| Corrected transfer-plan learning check | <code>runs/plan_correction_20261203/REPORT.md</code> | <code>runs/plan_correction_20261203/known_waiting_final_600k/learning_curve.png</code> |
| Expanded route map | <code>mta_stage1/maps/expanded_service_routes.pdf</code> | <code>mta_stage1/maps/expanded_service_routes.png</code> |
| Latest Inwood paired case | <code>runs/inwood_storage_review/two_pm_case.json</code> | No plot; paired timing and safety JSON. |

The chronological repair record, complete test protocol, and paths for the other run reports are in [PROCESS_README.md](PROCESS_README.md).

## What the next agent should do

1. Read [PROCESS_README.md](PROCESS_README.md), the six-stage plan, the technical reference, and <code>runs/inwood_storage_review/two_pm_case.json</code>.
2. Resolve and test the remaining expanded terminal, fleet, and background-service test harness cases. Use small saved-state reproductions for each newly observed blockage.
3. Compare the all-train queue and trip traces against the exact inputs and hashes. Do not call the 59-overdue diagnostic a completed baseline.
4. Only after the user-established harness gate is clear, rerun the expanded timetable baseline with the real timetable and finite 518-train fleet. Trace delays during the run. Keep the frozen L reference unchanged.
5. Finish all-date passenger and scenario inputs, direct restore/restart checks, and compute measurements under the written six-stage plan. Do not choose a shorter scope or a final training allowance without the user.
6. Freeze the final training and evaluation manifests; run the planned L recreation, transfer study, seven-day study, and 28-day study. Record model hashes, seeds, matched scenarios, settings, and incomplete runs.
7. Write the final report from those frozen runs. Keep diagnostics, pilot learning curves, and implementation repair graphs labeled as development evidence.

The simulator uses documented operating facts and approved research assumptions. It is not an operational MTA model and does not establish real-world safety.
