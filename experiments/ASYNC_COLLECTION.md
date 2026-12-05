# Asynchronous L-only training

`AsyncTrainer` in `mta_stage1/scripts/parallel_collection.py` uses the existing
worker processes and central DQN learner. Each worker returns independently.
The parent assigns its next batch before training on the returned batch, so
simulation and learning overlap. Workers refresh weights between batches;
experience records retain the model version that generated each action.

At most one batch is outstanding per worker. The parent reserves the remaining
training allowance before assigning work, including the last partial batch.
Unique worker/job IDs prevent duplicate acceptance. A stalled or dead worker
stops training; neither continuing nor saving a new checkpoint is permitted.
Both sending and receiving have time limits, and failure cleanup terminates
workers before closing their pipes.

## Saving and continuing

`start(budget)` and `step()` support checkpoint requests during collection.
`save(path, identity)` stops assigning new work, accepts outstanding batches,
then saves the learner, worker state, unsent transitions, random states, budget,
and accepted-batch ledger atomically. The accepted count can advance during this
pause, by no more than the already reserved work. The saved count is authoritative.

`AsyncTrainer.restore(path, identity)` reconstructs physical simulation state by
replaying saved actions. Calling `run_to(budget)` continues collection; omitting
the exploration setting retains the saved value. Inputs/code identity must
match. Use the asynchronous class for asynchronous checkpoints; the old
`Trainer` remains the synchronous comparator.

Restoration is verified replay, not an instant simulator snapshot. Its cost
grows with history. Worker state and accepted work must match the checkpoint;
later multi-worker arrival order and model updates need not be identical across
launches. The single-worker test compares continuation from the same saved pause.

## Checks and reproduction

The [saved report](../runs/async_collection/REPORT.md) contains the fixed-budget
comparison, four-worker L-line restart, full-day evaluations, and exact frozen
baseline comparison. Use the pinned learner environment from the repository
setup instructions and new output directories:

```sh
rtk proxy .venv/bin/python -m pytest -q
rtk proxy env OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 .venv/bin/python experiments/run_async_comparison.py --output-dir runs/new-async-comparison --budget 100000
rtk proxy .venv/bin/python experiments/run_controller_interface.py timetable --output-dir runs/new-frozen-check
```

This is a bounded development comparison with a single run per method. It
does not establish general learning superiority, replace the frozen baseline,
or complete the final seven-/28-day RL studies. It addresses the asynchronous
collection prerequisite before the small L-plus-one-service transfer example.
