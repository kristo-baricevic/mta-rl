# L-only 20-second RL environment loop

The working entry point is `mta_stage1/scripts/rl_environment.py`. `TimedRLEnvironment.reset()` initializes the physical simulation; `step(actions)` advances 20 simulated seconds; `collect(env, policy)` yields one training transition per observed trip per decision interval. The final interval can be shorter at simulation cutoff.

## Decisions

- **Actions:** request 0%, 25%, 50%, 75%, or 100% of the permitted mainline speed. A lower request causes physical braking; it never changes speed instantaneously. Requests continue to obey stopping-distance and track-occupancy protection.
- **Protected movements:** terminal/crossover movements remain atomic in the existing simulator. Only action 4 (continue the prescribed movement) is valid while a movement cannot be controlled online. Ordinary mainline movements accept all five actions. If a route changes within an interval, the physical movement's restrictions take precedence.
- **Observations:** current speed, remaining movement distance, time relative to the next scheduled arrival, remaining scheduled stops, nearest train ahead on the same track, time until departure readiness, and whether the movement is locked. `vector()` has seven numeric features; identifiers and timestamps remain metadata. No-train-ahead uses the finite sentinel 1,000,000 meters. This is a small initial observation set, not the final German-paper feature recreation.
- **Reward:** +1 for physically arriving at each scheduled stop after the origin, in order. The final stop earns that same +1 once, with no extra completion bonus. No punctuality penalty or passenger-transfer reward is included yet.
- **Episode identity:** a timetable trip is a learning episode. The vehicle persists after trip completion. Transitions never use the next trip as the previous trip's next observation.
- **Timing:** a new trip that appears between global decision ticks waits until the next tick for its first action. This is an explicit RL timing assumption and can add up to 20 seconds relative to native event decisions.
- **Cutoffs:** trip completion is `terminated=True`. An unfinished trip at simulation cutoff is `truncated=True` with its actual final observation retained. A caller's `max_steps` collection limit simply pauses the continuing environment and does not mark a terminal transition.
- **Frozen controller:** the existing native-event `RailEnvironment` and `FollowTimetable` remain the reference. The new loop is optional; it does not retime the frozen timetable controller.

## Key code

```python
env = TimedRLEnvironment()
observations = env.reset()
actions = {trip: 4 for trip in observations}  # fixed maximum-speed smoke policy
result = env.step(actions)                   # advances 20 simulated seconds
```

```python
for transition in collect(env, policy, max_steps=100):
    # observation, action, reward, next_observation,
    # terminated, truncated, elapsed_s, and trip_id
    replay.add(transition)  # illustrative integration point; replay is not built here
```

The actual collector yields transitions; it does not include replay storage, a neural network, Double DQN targets, or optimizer updates. Those are the next portion of implementation-plan Task 3.1, which remains incomplete.

## Checks and reproducibility

Sixteen focused tests cover 20-second timing, in-motion braking/stop/resume, ordered stop rewards, single final-stop reward, continuing vehicle identity, trip boundaries, cutoff versus completion, collection pause/resume, reset, invalid actions, locked movements, a stopped train ahead, an emergency stop that speed requests cannot override, and cached physical observations. Observations index newly added movements rather than repeatedly scanning the full day's history.

Validation on 2026-11-24: all **203 tests passed**. The fresh [24-hour timetable comparison](../mta_stage1/physical_results/rl_loop_baseline_24h/reference_comparison.json) matched every compared reference record exactly: 554 trips, 22,645 stops, 22,945 movements/protection waits, assignments, terminal waits, and final-state/path files. The original frozen archive also passed verification for all 1,193 files, unchanged.

The [real L-line collection run](../runs/l_rl_loop_verified/summary.json) produced 59,201 transitions, 451 completed learning trips including warmup, and exactly 10,366 rewards for 10,366 reached stops. All 10 scored-hour trips completed; no occupancy, body-coverage, motion-bound, or stopping-distance violations were found. These counts validate collection, not learned performance.

Short-run limitation: 24 of 25 vehicles finished final storage. L003 remained waiting for `final_myrtle_storage`, blocked by L025, after all passenger trips ended. The earlier one-hour live-transfer example also has incomplete final storage. This smoke run is not a new accepted operational baseline; the separate full-day timetable run reproduces the frozen reference, including its completed storage. Storage rules were not changed to conceal the short-run limitation.

From the repository root, using the project Python environment:

```sh
rtk proxy python -m pytest mta_stage1/tests/test_rl_environment.py -q
rtk proxy python experiments/run_l_rl_loop.py --hours 1 --output-dir runs/l-rl-example
rtk proxy python experiments/run_controller_interface.py timetable --output-dir runs/l-rl-baseline-check
```

Use new output directories. The real L-line smoke test includes the existing fleet setup/warmup and drain around its scored hour. Learning-trip and reward totals therefore include warmup trips; the scored-trip counts are reported separately. Its policy is fixed, not learned, and its punctuality is not an RL performance result.

The physical braking change is enabled only for states receiving dynamic RL speed requests. The dispatch filter is enabled only by the RL adapter. Both default to the original behavior for the timetable controller. Unrelated transfer-holding work in this checkout was left untouched.
