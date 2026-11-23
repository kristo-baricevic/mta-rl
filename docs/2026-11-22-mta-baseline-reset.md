# L-only baseline reset implementation plan

> Execute in the main agent, using the executing-plans workflow. No subagents. This is a proposed replacement for the Stage 2.2 terminal strategy, not a claim that the replacement has run.

**Goal:** Establish one understandable terminal operating plan that runs the published L timetable with 25 physical trains, and explains every remaining delay.

**Architecture:** Retain the input data, prescribed physical paths, motion and track protection. One terminal dispatcher owns incoming platform choice, the next departure assignment, and storage decisions together. The movement engine executes and checks those decisions; it does not independently optimize platforms.

**Tech stack:** Existing Python and Parquet package; no new simulator framework, solver dependency or learning algorithm.

**Spec:** [Accepted project scope](../specs/2026-11-16-mta-rl-scope.md), [six-stage project plan](2026-11-16-mta-rl-implementation.md), and the user's request to assess and simplify the baseline strategy.

**Demonstration completed, 22 November:** [Results and complete timestamps](../mta_stage1/TERMINAL_DEMONSTRATION.md). Four one/two-train fixtures and the busiest real-timetable hour were executed without changing operating rules. The busy replay matches the baseline exactly. This completes the user-requested diagnostic demonstration; the replacement dispatcher and broader reset tasks below remain unimplemented.

## Assessment

The data collection and physical simulator are useful. The repeated regressions are concentrated in how the baseline assigns and coordinates terminal work, and how results are assessed. Replacing the entire simulator would discard useful work without addressing that boundary.

Current operating decisions are split across four places:

| Code | Current decision | Problem |
|---|---|---|
| `finish_l_inputs.py` | Assign each physical train a chain of trips using nominal times | Platform and crossover availability are not part of that assignment |
| `platform_plan.py` | Choose platforms from those fixed chains | It scores incoming lateness, not the following departure or crossover conflicts |
| `terminal_coordination.py` | Coordinate Canarsie yard exits with platforms | This is a separate promise that incoming passenger movements must accommodate |
| `physical_core.py` | Honor preferences, wait conditionally, then choose another path | The execution engine contains operating policy as well as physical enforcement |

The two-platform planner uses scheduled arrival-to-departure intervals. Those are not exact physical occupancy intervals: the rear of a departing train takes time to clear, and arriving movements may reserve their destination before arrival. An interval coloring with no overlap therefore does not prove a physically executable terminal plan.

The old newest-arrival assignment could bypass a waiting train for hours. Oldest-ready assignment removes that behavior but does not, by itself, solve terminal scheduling. The old platform planner could keep a long-waiting train on one platform and reuse the faster arrival platform repeatedly; removing that long stay changes the pattern. The former punctuality result was not a trustworthy target operating plan.

### Verified numerical findings

For the current 10 mph assumptions:

| 8 Av movement | Platform 1 | Platform 2 | Scheduled station-to-station time |
|---|---:|---:|---:|
| Arrival from 6 Av | 88.53 s | 46.98 s | 60 s for all 277 scored arrivals |
| Departure to 6 Av | 46.97 s | 88.41 s | 90 s for all 277 scored departures |

These are clear-track motion times, excluding the separate 120-second terminal preparation. A platform 1 arrival leaving 6 Av on schedule cannot arrive on schedule under these assumptions. That is not a queueing problem. Conversely, platform 2's quicker arrival does not mean its whole turnback is quicker: its outgoing movement uses the crossover instead. Whether repeated use of platform 2 can handle the timetable requires a physical terminal test.

Of the latest run's 41 newly late trips, 38 changed from platform 2 to platform 1 at 8 Av. All 38 left the preceding station at the same time as before and gained 28.53 seconds of lateness. Thirty followed the newly computed platform preference; eight used the other platform. The exact blocking reasons for those eight, and the three Canarsie cases, remain to be traced. Twelve other trips became exactly on time, giving the net loss of 29.

Evidence: [saved assessment](../mta_stage1/fleet_reuse_investigation/strategy_assessment.json), [latest runs and assumptions](../mta_stage1/FLEET_REUSE.md). These findings do not prove that the published timetable is infeasible, or establish real MTA crossover speeds.

## Constraints

- Preserve the real timetable, all stops and service patterns, and exactly 25 physical trains. Do not increase speeds, shorten preparation, drop trips or add vehicles to obtain a better score.
- Retain 10 mph as the assumed base crossover speed and 15 mph as the comparison; retain 120-second terminal preparation.
- Permit only declared physical paths. Storage requires an actual movement to an available, reachable position and an actual return movement.
- Keep the original archive unchanged. Work in `outputs/mta_stage1`.
- Preserve the project sequence: L-only recreation, then connected services and passenger transfers. This supplement addresses Stage 2.2; it does not replace the six stages.
- Use `rtk` for commands. No new dependencies or broad code reorganization in this correction.
- No promise of literal zero delay until the timetable and assumed movement times have passed a feasibility check.

## Proposed operating rule

At each terminal, consider the next scheduled arrivals and departures together. For an incoming train, compare the two permitted platforms using the arrival path, preparation, outgoing path and occupied tracks. A platform choice must include how that train will leave; an outgoing train may not be selected independently of its physical location.

Use a physically present, ready train for the earliest compatible unserved departure. Keep a committed arrival or departure stable unless it becomes physically unavailable; record any change and its reason. A train cannot be promised to two trips. A later ready train does not bypass an earlier one without a recorded reason such as incompatible position, path conflict, or avoiding a missed scheduled departure.

At Canarsie, plan surplus storage and the required return together, checking upcoming departures before sending a train away. The 1,000-second gap rule and a one-time free-slot check must not be the sole storage decision. If there is no safe storage movement, report the actual constraint; do not silently leave a train occupying a passenger platform for hours. Do not invent routine storage at 8 Av.

Use scheduled future service, which is known, but never assume a future movement has already completed. Physical readiness and protection remain authoritative. No global optimizer is proposed initially: test the two local platform choices and compatible departures. A failure of this simple rule is not proof of physical infeasibility.

## Task 1 — Make the result explain itself

**Files:** extend `scripts/report_fleet_reuse.py`; add `scripts/compare_trip_traces.py` and `tests/test_trip_trace_comparison.py`; add decision-event output in `scripts/physical_core.py` and the baseline runner.

**Interface:** `compare_trip_traces(before_dir, after_dir) -> dict`, keyed by trip and stop. Include signed arrival/departure differences, first divergence, physical train, chosen path/platform, and supporting decision IDs. Unknown causes stay explicitly unknown.

- [ ] Write tests for a changed final path, an inherited late departure, recovery before the final stop, and an unexplained wait. Assert the first changed stop and before/after times, not only the daily average.
- [ ] Run the focused test, observe the missing behavior, then implement the comparison and run it again.
- [ ] Log each changed dispatch decision and each change in the reason a request is blocked, with start/end times, blocking train/resource, planned and chosen path, and schedule target. Record short waits too; the current detailed-block log starts after 30 minutes and cannot explain 28-second regressions.
- [ ] Reproduce the 38 known 8 Av path changes automatically. Resolve or explicitly retain the remaining unknowns; do not invent a causal label from correlation alone.

**Completion:** Every worsened trip is listed when a run finishes. Unexplained regressions prevent declaring the change finished. Report intermediate stops and first departures as well as final arrivals, so a slow outgoing crossover cannot disappear from the assessment simply because time is recovered later.

## Task 2 — Establish an understandable terminal example

**Files:** add `scripts/check_terminal_cycle.py`, `tests/test_terminal_cycle.py`, and `terminal_strategy/` output tables. Reuse `Motion`, `Route`, `Protection`, and prescribed paths; do not create a second motion model.

**Interface:** `check_terminal_cycle(arrivals, departures, initial_trains, paths) -> dict` returns an ordered list of arrival/preparation/departure events and explicit timing or occupancy failures. This is a diagnostic fixture, not a claim of full-line feasibility.

- [ ] Pin the clear-track 8 Av times above and preparation timing in a small fixture. A 60-second platform 1 arrival must report the approximately 28.53-second shortfall without other trains present.
- [ ] Test one complete turnback through each platform, then two trains with overlapping arrival and departure movements. Check full-train clearance and that independent paths can proceed together.
- [ ] Replay a representative busy sequence from the actual timetable. Include real initial occupants and boundary movements; do not start the terminal empty in the middle of the day.
- [ ] Compare repeated use of one platform with use of both. Save a short chronological table showing what each train does and why it waits. If the simple rule fails, inspect the small sequence and its permitted alternatives before changing the rule or parameters.

**Completion:** A reader can follow the terminal sequence without reading the simulator. Failures are identified as incompatible timing assumptions, a physical conflict, or a decision the proposed rule got wrong. A local failure is not labeled a proof that no full-day plan exists.

## Task 3 — Give terminal operation one owner

**Files:** add `scripts/terminal_dispatch.py` and `tests/test_terminal_dispatch.py`; integrate through `scripts/run_physical_baseline.py`. Retire the operating-policy branches in `platform_plan.py`, `terminal_coordination.py` and `physical_core.py` only after equivalent physical checks pass.

**Interface:** `TerminalDispatcher.decide(now, terminal_state, scheduled_requests) -> list[DispatchDecision]`. Each decision names the actual train, trip or storage task, exact prescribed path, earliest start, and a reason. The engine accepts or blocks that path and returns actual completion events; it does not choose a different platform silently.

- [ ] Test oldest compatible ready-train reuse, simultaneous arrivals, no ready train, a full yard, a delayed return from storage, and a missed planned departure. Keep every requested trip in the results.
- [ ] Implement the operating rule above against Task 2's terminal fixtures. Use deterministic ties based on request order and physical location; merely renaming train IDs must not change service timing.
- [ ] Replace each train's immutable full-day trip coroutine with requests assigned by the shared dispatcher. Keep physical train identity and motion state persistent; record the resulting assignments for replay. No unfinished trip can donate its train to another departure.
- [ ] Fold yard exit/platform commitments into this same decision owner while retaining the full-train waiting position, preparation checks and physical movement restrictions.
- [ ] Remove superseded preferences and fallback waits from the new path. Keep the archived baseline as a comparison, not another interacting controller.

**Completion:** Changing storage or train assignment cannot silently change an unrelated platform plan. Every such change is an explicit dispatcher decision. The revised assignment method is documented as a research assumption replacing Stage 2.2's old offline-chain strategy. Later RL comparisons must use the same fleet-management rules across control methods.

## Task 4 — Validate once, with explanations attached

- [ ] Run the full tests, both 24-hour crossover profiles, and the half-second base comparison. The command for each candidate must produce the per-trip comparison automatically before reporting success.
- [ ] Require all 554 scored trips retained and completed, the same 25 trains conserved, no early departures, and no violations of the implemented motion/protection checks. Check all intermediate stops, not only final arrivals.
- [ ] Require no unexplained terminal wait over 30 minutes; explicitly inspect shorter waits that block another train. All planned storage must be physically executed or reported as failed.
- [ ] Explain every worsened trip. An assumption conflict is allowed as a reported finding; an unexplained regression or avoidable dispatch failure is not an accepted fix. Do not require matching an old result that benefited from unrealistic hours-long parking.
- [ ] Run two continuous service days with no midnight reset, while keeping subsequent scheduled duties available beyond the scoring boundary. No train may begin end-of-experiment parking while it still has work in the continuation. Compare the first-day trace with a matching extended-boundary run.
- [ ] Only after these pass, extend the nominal checks to seven days. Keep the proposal's final 28-day experiments in Stage 5. Resume learning-interface work after the L baseline is understood.

**Commands:** from `outputs/mta_stage1`, use `rtk proxy .venv/bin/python -m pytest tests -q` and the existing baseline CLI for 10/15 mph and `--step-s 0.5`. Task 3 must expose its new dispatcher as an explicit run option and write to a new result folder until accepted. Task 4 must add an explicit continuation boundary rather than reuse the old final-parking cutoff unchanged.

## Review focus and stop rules

- The fast incoming path has a slower outgoing path: test both halves of the turnback (Task 2).
- A promised yard return is not a present train: enforce actual readiness (Task 3).
- A full yard cannot be solved by inventing space or blocking the line indefinitely (Task 3).
- Small final delays can hide larger intermediate delays or be caused by a different path: inspect every stop (Tasks 1 and 4).
- A one-day finish routine can conceal a next-day problem: retain continuation duties (Task 4).

Self-review: the plan retains fixed passenger routes and the finite fleet; rejects treating a greedy failure as infeasibility; includes outbound movement, initial state and continuation; preserves protection while removing duplicate operating decisions; and introduces no new solver or simulator. If the small terminal example cannot be explained, stop there. Do not add another full-day preference rule and hope the aggregate improves.
