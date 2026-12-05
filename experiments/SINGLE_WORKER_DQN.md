# Single-worker APEX-style DQN learner

**Current observation extension:** [Planning observations v3](OBSERVATIONS_V3.md) supplies speed-limit lookahead, departure/arrival-target deadlines and present route clearance, including clear alternatives to a blocked preferred platform. New models use 36 inputs; old seven-input checkpoints retain their own schema. See the [current comparison](../runs/punctuality_v3/REPORT.md). This changes observations and the network input layer, not physical rules or the frozen baseline.

**Current optional extension:** [Punctuality v2](PUNCTUALITY_V2.md) enables departure holding and speed changes throughout terminal passenger approaches, with ongoing arrival/departure lateness penalties. A fresh three-pass model completes all 554 evaluation trips within one minute of their final scheduled arrivals, but averages 7.79 seconds late versus 0.61 for the timetable policy on the same v2 simulator. See the [full comparison](../runs/punctuality_v2/REPORT.md). The historical sections below describe the earlier mainline-only interface. The original frozen baseline remains unchanged.

**Action-control audit:** The corrected model's speed requests reach physical motion, but matching final lateness does not mean matching journeys. Across 11,955 intermediate arrivals, RL averages 1.360 seconds late versus 0.031 for the timetable controller. Shared scheduled-departure rules and prescribed terminal approaches explain why final scores converge. Future evaluations include every station, not just trip endpoints. See the [action audit and station comparison](../runs/dqn_action_audit/REPORT.md). No physics or learner changes were required for this audit.

**Latest training revision:** Training through the complete pre-scoring period and changing the future-reward discount from 0.99 to 0.95 produced a model that matches the frozen timetable's final-arrival lateness for all 554 trips: all within one minute, averaging 0.42 seconds late. It still has 23 late first departures (up to 50 seconds) and more stopped time. This is one timetable used for development, not an independent generalization test. The physical simulator and frozen baseline remain unchanged. See the [investigation, controlled comparisons, and graph](../runs/dqn_training_revision/REPORT.md).

**Original full-day evaluation:** The initial model completed all 554 scored trips but only 256 arrived within one minute; average final lateness was 104.16 seconds. A maximum-speed control using the same 20-second environment matched the timetable baseline's punctuality, isolating the learned policy as the source of the poor results. See the [original comparison](../runs/dqn_full_day_evaluation/REPORT.md).

The learner is implemented in `mta_stage1/scripts/apex_dqn.py`, connected to the 20-second L-line environment through `experiments/train_single_worker_dqn.py`. One process runs the simulator and learning updates on CPU. This implements the learner components used by APEX; it is not yet distributed APEX or a complete recreation of the German experiment.

## What learns

- A shared dueling neural network with two 64-unit hidden layers estimates five speed-action values. Observations use the existing seven features, scaled by fixed documented constants and clipped to [-10, 10]. A schema hash protects checkpoint compatibility.
- Double DQN uses the online network to select an allowed next action and the target copy to evaluate it. Terminal examples do not call either next-state network.
- Up to three consecutive rewards are combined per trip. Rewards never cross trip boundaries. A final partial 20-second interval gets a proportional discount. Unfinished trips retain their actual next observation for bootstrapping when collection ends.
- Prioritized replay holds up to 10,000 examples, samples with exponent 0.6, and applies importance weights with exponent 0.4. Overwritten slots reject stale priority updates. Sampling scans the small replay array; a tree-based implementation may be warranted at larger scale.
- The optimizer uses Adam, a Huber prediction-error loss, and gradient clipping. The target copy is refreshed every 100 updates in the L-line run. Exploration decays toward a 10% chance of trying a random allowed speed.
- Checkpoints preserve online and target networks, optimizer state, replay, pending three-step sequences, counters, and random-generator states. Tests reproduce the next learner update exactly after loading. The physical simulator itself is not checkpointed; this is not a claim of whole-simulation restart support. Load only trusted local checkpoint files.

## Simple learning test

The small example has two situations: a red signal where waiting is the right action, and a green signal where going earns a reward. Departing at red ends the example with no reward. This is an abstract learning test, not an override of real train protection.

With seeds 7 and 11, correct greedy choices improved from **one of two to both** after 500 episodes. The saved/reloaded models made the same correct choices. Each run saves `learning_curve.csv`, `summary.json`, and `learner.pt`.

Saved evidence: [seed 7 results](../runs/dqn_toy_verified/summary.json), [learning curve](../runs/dqn_toy_verified/learning_curve.csv), and [seed 11 results](../runs/dqn_toy_seed11/summary.json).

## Small L-line training experiment

Seed 7, 2,000 decision intervals, one worker:

| Measure | Result |
|---|---:|
| Simulated duration | 11.11 hours |
| Training examples | 10,495 |
| Learning updates | 2,607 |
| Completed learning trips | 62 |
| Scheduled-stop rewards | 1,573 |
| Active trips at collection cutoff | 13 |

The network's weights changed and checkpoint predictions matched exactly after reload. Physical checks found no occupancy, body-coverage, movement-bound, or stopping-distance violations. The 13 active trips remain unfinished, not successes or terminal failures.

This bounded run uses real L-line timetable trips during the existing setup/warmup period. It does **not** reach the designated scored day. It is a training integration experiment, with exploration active, not a frozen-policy evaluation or evidence of improvement over the timetable controller.

Saved evidence: [L-line results](../runs/dqn_l_line_verified/summary.json), [training curve](../runs/dqn_l_line_verified/learning_curve.csv), [input/source manifest](../runs/dqn_l_line_verified/manifest.json), and [learner checkpoint](../runs/dqn_l_line_verified/learner.pt). A repeat with the same seed reproduced the reported counts.

## Validation and baseline

All **213 tests passed**. New direct checks cover three-step arithmetic, Double DQN selection/evaluation, action masks, terminal all-invalid masks, truncation, episode separation, replay probabilities and weights, stale replay updates, target refresh timing, checkpoint continuation, and exploratory actions.

The original frozen archive passed verification for all **1,193 files**, unchanged. No physical simulator, timetable controller, reference result, operating assumption, or frozen dependency lock was modified in this learner task. PyTorch and its dependencies have a separate optional lockfile.

## Run it

From the repository root, using Python 3.14 and a project virtual environment:

```sh
rtk proxy .venv/bin/python -m pip install -r mta_stage1/requirements-learner.lock
rtk proxy .venv/bin/python -m pytest mta_stage1/tests -q
rtk proxy .venv/bin/python experiments/train_single_worker_dqn.py toy --output-dir runs/my-dqn-toy
rtk proxy .venv/bin/python experiments/train_single_worker_dqn.py line --steps 2000 --output-dir runs/my-dqn-line
```

Choose new output directories. The runner records versions, input/source hashes, settings, training curves, results, and a learner checkpoint. It refuses to overwrite an existing run.

Next: evaluate the corrected model on additional scenarios and training seeds using intermediate station timings as well as trip completion. Review observation/reward choices and the scope of shared timetable/terminal control against the German experiment before treating this as a recreation result. End-to-end simulator restart, multiple simulation workers, and long disruption studies remain future work. Failed development runs are debugging records, not experimental comparison conditions.
