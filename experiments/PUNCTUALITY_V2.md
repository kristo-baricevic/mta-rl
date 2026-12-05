# Departure holding, terminal speed control, and punctuality reward

Use `TimedRLEnvironment(..., control_version='punctuality_v2')` to enable this
extension. The default is still `legacy`. The frozen baseline is unchanged.

The model chooses every 20 seconds among stop/hold, 25%, 50%, 75%, and 100% of
the permitted speed. At a pending station departure, stop means hold in place
without reserving the exit route. Once moving, stop requests physical braking.
Terminal passenger movements now accept updated speed requests throughout their
approaches, including across multiple track segments and mandatory phase pauses.

The simulator still selects permitted routes/platforms, assigns the finite fleet,
and schedules empty and storage movements. Minimum station stops and no early
departures remain in effect. All train-body, track-occupancy, switch, local speed,
acceleration and braking constraints remain enforced. Emergency stops override
subsequent requests to accelerate. This extension learns speed and extra holding,
not fleet assignment or unrestricted routing.

## Reward

Each reached scheduled stop earns +1. During each decision interval, subtract
one point per minute spent overdue for each scheduled arrival and departure.
For a deadline `d`, actual event time `a` (or the interval end if unfinished),
the interval's overdue seconds are `max(0, min(end, a) - max(start, d))`.
Both arrival and departure lateness count. Early arrivals incur no penalty;
early departures are physically forbidden. Overdue events are penalized before
completion, so holding forever does not escape the penalty.

Penalties accrue while that trip's learning episode is active. Lateness inherited
before the vehicle becomes available is not charged retroactively. Evaluation
reports actual lateness and includes all requested trips, regardless of episode
boundaries. Stop-event logs retain the +1 components; returned transition rewards
also include the overdue penalty.

This is a changed punctuality objective, not an exact recreation of the German
stop-only reward. Checkpoint compatibility is checked using the version recorded
alongside the model. The seven observation fields and five actions are unchanged;
local speed limits are enforced by the simulator but not a separate learned input.

## Training and comparison

The initial v2 run trains a fresh single-worker DQN for three complete passes
through the available pre-scoring timetable, seed 7, discount 0.95. Each pass ends
10 seconds before the scored day. Exploration decays from 100% to 5% over 30,000
examples. Other learner settings remain in the saved manifest/summary. No old
model weights or replay are reused. Evaluation disables learning and exploration.

The main comparison uses the same v2 physical model and 20-second decision
opportunities for both policies. The timetable policy paces mainline travel
toward published times and clears terminal paths at permitted speed. It uses
route geometry and the current task's target to compute speed requests; the
learned policy uses its seven observation fields. This is not a claim that their
input representations are identical. The original native-event frozen timetable
is a separate reference, not silently replaced by the v2 timetable run.

Full station-level comparison and results: [saved report](../runs/punctuality_v2/REPORT.md).

```sh
rtk proxy python experiments/run_punctuality_v2.py train --epochs 3 --output-dir NEW_TRAIN
rtk proxy python experiments/run_punctuality_v2.py timetable --output-dir NEW_TIMETABLE
rtk proxy python experiments/run_punctuality_v2.py learned --checkpoint NEW_TRAIN/learner.pt --output-dir NEW_RL
```

## Code and checks

- `mta_stage1/scripts/terminal_control.py`: online terminal movement, braking and
  local-speed lookahead, progressive track release, emergency-stop handling.
- `mta_stage1/scripts/physical_core.py`: optional terminal-motion hooks; no change
  to the default dispatch/motion behavior.
- `mta_stage1/scripts/rl_environment.py`: versioned control, holding, terminal
  observations and ongoing lateness costs.
- `experiments/run_punctuality_v2.py`: bounded training, version checks, matched
  evaluation, manifests and action traces.
- `mta_stage1/tests/test_terminal_control.py`: slowing, stopping, switching
  conflicts, continued protection while stopped, mandatory pauses, emergency
  priority, holding and reward arithmetic, including unfinished events.

This remains one training seed and one scored timetable, not a generalization
study. Distributed APEX, transfers in the training objective, and disruption
studies remain separate work. Failed development runs are not comparison arms.
