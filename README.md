# MTA railway reinforcement-learning research

An L-line physical simulator and validated timetable-following baseline, providing the starting point for railway RL and passenger-transfer experiments.

## What the environment simulates

The working simulator runs the L line using the published timetable, processed track geometry, station positions, and a finite fleet of 25 trains. Trains accelerate, brake, stop at stations, turn around at terminals, and return to storage between assignments. Track protection prevents conflicting movements and keeps following trains separated using their spacing and stopping distance. Terminal and yard movements compete for physical track space.

The published timetable is an input. Missing operating details—including crossover speeds and terminal preparation times—are labeled research assumptions calibrated to produce a usable baseline. This is a research model, not a reproduction of MTA's signaling system or proof of operational safety.

### Controllers

`RailEnvironment` provides a common `reset` / `step` / `run` interface. Controllers receive observations of pending service movements and request permitted speed settings. The simulator retains control of track access, prescribed routes, platform allocation, and safety constraints.

- **FollowTimetable** selects a permitted speed that aims to meet the next scheduled arrival.
- **DepartWhenAllowed** requests the maximum permitted speed, while still respecting scheduled departure times and physical constraints.

These controllers can choose different speeds yet finish trips at the same times because faster travel can turn into longer station waits. See the [controller comparison](experiments/CONTROLLER_COMPARISON.md).

Decisions currently occur at the simulator's event boundaries before movements start. Fixed 20-second decisions during motion, learning rewards, and APEX DQN training are not implemented yet. See the [controller interface](experiments/CONTROLLER_INTERFACE.md).

### Passenger transfers

An optional passenger component follows groups getting off an inbound train, walking to a connecting platform, waiting, boarding, and getting off at their destination. Actual physical arrivals and departures drive these events. Walking and boarding take time; full trains leave people waiting; partially available capacity splits a group without losing anyone from the counts.

Boarding already underway must finish before departure. New boarding cannot start after departure is requested. The engine records walking, waiting, boarding, onboard, and getting-off time separately. It records both the original missed connection and later trains that leave the same passengers behind. Unfinished passengers remain counted at the cutoff.

The current integration supports one transfer location and one onward ride per group, with multiple trains and groups. Walking times, capacities, demand, and boarding rates in the examples are synthetic assumptions. Boarding occurs in timed groups, so group size can affect departure delays. Other subway lines, multiple successive transfers, and realistic passenger demand remain future work. Passenger connections do not grant trains permission to change tracks.

- [Live integration and limits](experiments/LIVE_PASSENGER_TRANSFERS.md)
- [Several-train tests, results, and fixes](experiments/MULTI_TRANSFER_REVIEW.md)
- [Readable passenger counts and event timeline](experiments/multi_transfer_verified/README.md)

## Frozen baseline v1

The accepted baseline keeps the published timetable and 25-train fleet. All 554 trips begin exactly on time; 552 finish within 30 seconds and all finish within one minute. Average final-arrival lateness is 0.42 seconds. Continuous 48-hour and half-second-step confirmations pass. The original frozen release recorded 124 passing tests; the current working version passes 187.

Operating speeds, terminal preparation and some protection rules are explicitly labeled research assumptions, not verified MTA operating instructions. Some intermediate-stop delays remain. No RL policy has been trained in this version.

- [Full results, assumptions and limitations](mta_stage1/CALIBRATED_BASELINE.md)
- [Source and input documentation](mta_stage1/README.md)
- [Baseline identity, checksums and accepted runs](baselines/l-only-nominal-v1-2026-11-22/freeze.json)
- [Implementation plan](docs/2026-11-16-mta-rl-implementation.md)
- [Technical reference](docs/2026-11-16-mta-rl-technical-reference.md)

The `mta_stage1/` tree is the working simulator, now extended with the [common controller interface](experiments/CONTROLLER_INTERFACE.md). The frozen tag and release preserve the original package; its reference result files are unchanged. The three accepted runs are `calibrated_service_24h`, `calibrated_service_24h_step0.5s` and `calibrated_service_48h`; other development runs are not accepted reference results.

## Verify and run

Use the Python version and pinned dependencies recorded in [the package](mta_stage1/pyproject.toml) and [requirements.lock](mta_stage1/requirements.lock). The local virtual environment and raw supplemental downloads are excluded; processed simulator inputs are included.

Python **3.14** is required by the current package. From the repository root, create an environment and install the pinned dependencies (including pytest):

```bash
rtk proxy python3.14 -m venv .venv
rtk proxy .venv/bin/python -m pip install -r mta_stage1/requirements.lock
```

Commands below use RTK, the command wrapper required by this project's workflow. Output directories must be new; the experiment scripts refuse to overwrite existing results.

```bash
rtk proxy .venv/bin/python -m pytest mta_stage1/tests -q
rtk proxy .venv/bin/python experiments/run_controller_interface.py timetable --output-dir runs/timetable-recheck
rtk proxy .venv/bin/python experiments/run_controller_interface.py maximum_speed --output-dir runs/maximum-speed-recheck
rtk proxy .venv/bin/python experiments/live_transfer_demo.py --output-dir runs/live-transfer-example
rtk proxy .venv/bin/python experiments/multi_transfer_scenario.py --output-dir runs/multiple-transfers
```

The live L-line example deliberately transfers passengers between same-line timetable trips to test the connection between components. It is not a claim about a useful real passenger itinerary. The several-train example uses independent approach tracks to isolate queue behavior; it does not measure shared-track congestion.

## Tests and current results

The **187-test suite** covers physical movement, occupancy and stopping-distance protection, terminal turnbacks, fleet/storage behavior, controller actions and reset, passenger accounting, and live transfer events. Passenger checks include:

- Actual train arrivals starting walks and actual destination arrivals completing journeys.
- Full trains, group splitting, queue order, and repeated missed connections.
- Passengers reaching the platform exactly at departure time.
- Boarding/alighting holding a physical train and delays reaching the next stop.
- Late inbound and connecting trains, cutoff accounting, and repeatable resets.
- Twelve repeatable variations in delays, group sizes, walking times, capacity, occupancy, and boarding rates.

In the seven-train example, the first two connecting trains are full, the third takes three people, and the fourth takes the remaining nine. All 12 passengers reach their destination; every checkpoint retains all 12 in the counts.

A fresh passenger-disabled 24-hour timetable run **exactly matches the frozen reference**: 554 trips, 22,645 stop records, 22,945 movement and protection-wait records, train assignments, terminal/yard waits, and compared final-state/path files. See the [saved comparison](mta_stage1/physical_results/multi_transfer_baseline_24h/reference_comparison.json). Passenger-enabled runs can legitimately differ when boarding takes longer.

Run simulations and tests in a working checkout: some commands write result files. Preserve the baseline tag and release; create a new version if reference assumptions or results change.

The exact original ZIP is a release asset, kept out of Git history. Download and verify it with:

```bash
rtk proxy gh release download l-only-nominal-v1-2026-11-22 --repo kristo-baricevic/mta-rl --pattern '*.zip' --dir baselines/l-only-nominal-v1-2026-11-22
rtk proxy python3 baselines/l-only-nominal-v1-2026-11-22/verify.py
```

Some historical documents retain local paths from the original workspace. Those paths describe provenance; they are not required locations for running the included simulator.
