# Speed limits and planning information

**Current correction:** Terminal clearance now ignores already released track
behind a moving train. An active controlled stop is represented by a current
permitted speed of zero, without exposing future clearance time. The corrected
training and evaluation are documented in [controlled disruption tests](CONTROLLED_DISRUPTIONS.md).

`punctuality_v3` changes the observations and the learner's input layer. It uses
exactly the v2 motion, holding actions, punctuality reward, timetable policy and
track protection. The frozen baseline remains untouched.

## Information review

The previous seven values described speed, remaining distance, scheduled-arrival
lateness, remaining stops, the nearest train ahead, required waiting time and
whether motion was locked. They did not describe the speed limits of the path,
the departure deadline, or whether a stopped train was awaiting departure.

The model now receives 36 numeric inputs:

| Information | Why it is needed |
|---|---|
| Original seven fields | Preserve current motion, destination, timing and nearby-train context. |
| Current speed limit | Interpret what each fractional speed action requests. |
| Up to six upcoming limit changes, each with speed, distance and presence flag | See where to slow down or where a higher limit becomes available. Distances follow travel direction, including reverse travel. Unused slots are zero with presence false. |
| Time relative to the departure deadline | While awaiting departure, distinguish remaining time from already being late. While moving, this is elapsed time relative to the deadline, not a second measurement of actual departure lateness. |
| Current task's arrival target | Expose the same timetable target used by the timetable policy, including time needed for the next minimum station stop. |
| At-station and terminal-movement indicators | Distinguish a departure hold from stopping during movement, including terminal movement. |
| Provisional-route indicator | Do not imply an unassigned terminal platform is certain. |
| Current physical exit clearance, separately for the described route and for any permitted route | A blocked preferred platform must not look like all alternatives are blocked. These are current physical facts, not predictions or promises of coordinator admission. |
| Protected distance ahead | Give the distance to the first track resource currently owned by another train, using the same route-distance representation as track protection. |
| Remaining distance in the current movement phase and the next phase's required pause | Describe a required stop or reversal inside a multi-phase path without confusing it with the passenger destination. |

The geometry of a pending terminal path can depend on platform choice. Before
admission we describe its preferred path (first path if none is preferred) and
mark the profile provisional when alternatives exist. After admission, observations
use the actual chosen path. Speed changes are shown through the remaining path;
phase-stop distance and pause are separate. A station stop is not mislabeled as a
posted zero speed limit. Profiles exceeding six changes fail explicitly rather
than silently dropping information. All paths encountered in the full-day run
fit this capacity.

The observations read only current state and published schedule/geometry. They
do not call dispatch or coordinator methods, change reservations, predict future
clearances, expose realized future arrivals, or supply a recommended action.

## Information deliberately still outside this experiment

The model does not receive passenger loads, transfer demand or future failures;
those are not active in this nominal L-only training experiment. It cannot know
when a currently blocked path will actually clear. The preferred pending path is
not a full distribution over alternative future platform assignments.

Acceleration, braking, train length and decision interval are fixed model
constants, not changing hidden per-train inputs. Routes, fleet assignments and
empty/storage moves remain prescribed. Trip-ending learning episodes still limit
credit across successive trips. This observation update does not claim to solve
all partial-observation or multi-trip coordination questions.

## Learning compatibility and budget

The original seven-input schema remains the default for old checkpoints. New
models use `Config(observation_version='punctuality_v3')`; their 36-input schema,
scales and action definitions have a distinct checksum. Evaluation checks both
the environment version and checkpoint observation version. Replay, three-step
returns, terminal next-state arrays and the first network layer use the selected
input size. Old checkpoints remain readable in their original environment.

Retraining starts from fresh weights and empty replay, seed 7, three full passes
through pre-scoring service, discount 0.95, with the existing two 64-unit hidden
layers and exploration schedule. The final checkpoint is evaluated once without
learning/exploration; it is not chosen by comparing scored-day checkpoint results.
This is one training seed on a development timetable already used by the project,
not a new independent generalization claim.

```sh
rtk proxy python experiments/run_punctuality_v2.py train --version punctuality_v3 --epochs 3 --output-dir NEW_TRAIN
rtk proxy python experiments/run_punctuality_v2.py timetable --version punctuality_v3 --output-dir NEW_TIMETABLE
rtk proxy python experiments/run_punctuality_v2.py learned --version punctuality_v3 --checkpoint NEW_TRAIN/learner.pt --output-dir NEW_RL
```

## Code and evidence

- `mta_stage1/scripts/planning_observations.py`: pure feature construction and the fixed lookahead layout.
- `mta_stage1/scripts/rl_environment.py`: opt-in v3 observation enrichment; no new physical behavior.
- `mta_stage1/scripts/apex_dqn.py`: versioned encoding, input dimensions, returns and checkpoint checks.
- `mta_stage1/tests/test_planning_observations.py`: boundaries, reverse travel, provisional routes, current blockers, no observation-side mutation/future-event leakage, identical v2/v3 motion under matching actions, and model/replay compatibility.
- [Saved comparison and graph](../runs/punctuality_v3/REPORT.md).
