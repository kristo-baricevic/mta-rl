# Common controller interface — 23 November 2026

Implemented `RailEnvironment.reset()`, `decisions()`, `step(actions)`, `run(controller)` and `export(output_dir)`, with interchangeable `FollowTimetable` and `DepartWhenAllowed` controllers. Both use immutable observations and the same action format.

The timetable controller **exactly reproduces the frozen 24-hour baseline**, not just its summary statistics. The maximum-speed controller exactly reproduces the previous comparison experiment.

| Compared records | Exact matches for each controller |
|---|---:|
| Scored trips | 554 |
| Stop records, including warm-up | 22,645 |
| Physical movements, including empty movements | 22,945 |
| Protection-wait records | 22,945 |
| Vehicle duties, including warm-up | 995 |
| Terminal/yard waits | 1,097 |

Final train positions, terminal claims, dispatch deferrals, protection rules and resolved movement paths also match exactly. Every requested trip completes; all 25 trains finish storage. No occupancy, body-protection or motion-bound errors were recorded.

## Contract

`reset()` creates a fresh simulator, fleet and starting state. A `DecisionBatch` contains a generation/sequence identifier, a common simulation timestamp, and train observations sorted by vehicle ID. It contains only eligible, pending passenger movements. Empty batches are valid while trains move or while only storage movements need dispatch.

For each train, the observation gives its current stopping position, earliest departure, scheduled arrival target and permitted speed options for its prescribed paths. The controller returns one `VehicleAction` per observed train, with a speed fraction for each prescribed path option. These are speed requests, not permission to choose an arbitrary route. Existing platform allocation, scheduled departure constraints, minimum stops and train protection remain authoritative.

Actions are validated as a complete batch before the simulator changes state. Missing, duplicate, extra, stale, non-finite, unsupported and over-limit speed requests are rejected. Generation identifiers also reject actions left over from an earlier reset. Reordering actions cannot change physical conflict resolution.

`step()` dispatches the validated requests, then advances **one native event/movement interval** using the existing engine. It preserves the original event ordering and the final dispatch at the cutoff. Speed is selected before a station-to-station movement; a pending train can receive an updated request while waiting to start. The interface does not yet change the speed of a movement already underway.

`FollowTimetable` chooses the lowest permitted speed fraction predicted to reach the next stop on time, preserving prompt terminal travel. `DepartWhenAllowed` chooses the full permitted speed. Physical protection can slow or stop either controller's train.

`export()` requires a completed run and a new output directory. It refuses to overwrite an existing directory. Results include action changes and hashes of the interface implementation in addition to the existing simulation records.

## Usage

From the repository root, with the recorded dependencies installed:

```python
import sys
from pathlib import Path
sys.path.insert(0, 'mta_stage1/scripts')
from rail_environment import RailEnvironment
from controller_interface import FollowTimetable, DepartWhenAllowed

env = RailEnvironment(profile='calibrated_service')
controller = FollowTimetable()  # Or DepartWhenAllowed()
batch = env.reset()
while not env.done:
    result = env.step(controller.act(batch))
    batch = result.decisions
env.export(Path('runs/my-new-run'))
```

`env.run(controller)` is a convenience loop over the same public `step()` method, not a different simulation path.

Reproduce the exact comparisons in fresh directories:

```bash
rtk proxy python3 experiments/run_controller_interface.py timetable --output-dir runs/timetable-recheck
rtk proxy python3 experiments/run_controller_interface.py maximum_speed --output-dir runs/maximum-speed-recheck
rtk proxy python3 -m pytest mta_stage1/tests -q
```

Saved full-run evidence: `mta_stage1/physical_results/interface_timetable_24h/reference_comparison.json` and `interface_maximum_speed_24h/reference_comparison.json`.

## Scope and review

This completes the requested common **baseline** controller interface. Fixed 20-second decisions during motion, hold actions, rewards, episode flags for learning, and the final RL observation schema remain Stage 3 work. Passenger handling and the expanded services also remain separate tasks. The wrapper is ready to extend; this is not an RL learner implementation or a claim that all of Stage 2 is complete.

**137 tests pass**, including 13 interface tests. Review checked action validation before mutation, stable observation order, reset isolation, cutoff ordering, collision protection, terminal constraints and output overwrite protection. Tests include an unexpected lead-train stop under maximum-speed requests and exact native-step equivalence. The selected event-driven interface and single-agent review follow the recorded scope rulings in `CONTROLLER_INTERFACE_PLAN.md`.

The frozen ZIP, tag and reference results are unchanged. Working simulator code now intentionally differs from v1, so the old snapshot's whole-package `check_bundle.py` and current-code hash checks in `report_calibrated_baseline.py` are not working-tree validation commands. Use the frozen release verifier for the original snapshot, and the interface comparison runner plus tests for this development version.
