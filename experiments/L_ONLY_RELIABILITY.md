# L-only reliability before transfers

The [saved report](../runs/l_reliability/REPORT.md) covers continuous operation,
random interruptions, restart, repeated training, and collector measurements.
These changes do not replace the frozen baseline.

## Components

- `random_disruptions.py`: seeded entry closures, car-mile accounting, failure
  thresholds, and repair events. Assumed rates are experiment inputs.
- `training_restart.py`: atomic single-worker checkpoints and verified action
  replay to reconstruct physical state, including events spanning midnight.
- `parallel_collection.py`: one learner with 1/2/4 spawned collectors, bounded
  batches, unique IDs, exact quotas, and checkpoint barriers. A failed round
  requires recovery from a checkpoint. It cannot be saved as a valid new state.
- `collector_environment.py`: explicit factories for the L model and the small
  physical test fixture.

An entry closure blocks new movements into its track part. Trains already
committed to a movement may clear it. A mileage failure applies physical braking
at the next native step, with the excess distance recorded. In failure-enabled
runs, empty trains are also interruptible; this optional mode has its own
zero-event comparison. Frozen/default empty movements are unchanged.

Checkpoint recovery replays recorded actions to reconstruct Python train
programs, then restores the learner and checks the state. It is not an instant
state snapshot. Distributed checkpointing saves the unsent worker transitions,
used random states, and accepted-batch records at a round boundary. Collectors
currently run in synchronous rounds, not a fully asynchronous APEX pipeline.

## Reproduce

Use a new output directory and the existing pinned learner environment. All
commands below run from the repository root.

```sh
rtk proxy .venv/bin/python -m pytest mta_stage1/tests experiments/test_transfer_holding.py -q
rtk proxy .venv/bin/python experiments/run_continuous_week.py --output-dir runs/new-week
rtk proxy .venv/bin/python experiments/run_random_disruption_day.py --output-dir runs/new-random-day
rtk proxy .venv/bin/python experiments/check_l_restart.py --output-dir runs/new-restart
rtk proxy .venv/bin/python experiments/run_training_consistency.py --output-dir runs/new-consistency --budget 100000
rtk proxy env OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 .venv/bin/python experiments/profile_collectors.py --output-dir runs/new-profile --seconds 900 --workers 1 2 4
```

The recorded seven-day run used the isolated scripts under
`runs/l_reliability/source_snapshot/mta_stage1`; pass that directory with
`--source-root` to reproduce that source version. Its input/config links point
to the unchanged working data.

The three training runs use new seeds 7, 19, and 43 with exactly 100,000 accepted
transitions each. Their fixed nominal evaluation does not learn. These bounded
runs test consistency; they are not selected replacements for the existing model.

The worker recommendation uses the smallest count reaching at least 90% of the
best measured throughput. Measurements cover L-only training, not the expanded
network. Remaining Stage 3 work includes fully asynchronous APEX, delayed
incident notices, expanded compute measurement, and final experiment budgets.
