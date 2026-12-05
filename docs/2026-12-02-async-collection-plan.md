# Asynchronous L-only collection

Authorized design: finish asynchronous collection before transfer work. Reuse the
existing learner, worker processes, physical simulator, and replay-based restart.
Each worker has at most one outstanding batch. Accept whichever worker finishes
first; dispatch its next batch before learning from the received batch. Reserve
the remaining training allowance before dispatch so no run exceeds its budget.
Saving stops new dispatch, accepts every outstanding batch, snapshots idle
workers, and atomically publishes the complete checkpoint. Restoration keeps the
accepted ledger, unsent transitions, learner state, and remaining allowance.
Arrival ordering after restart may differ; exact multi-worker model equality is
not promised. Single-worker continuation must remain identical.

## Tasks and completion checks

- [x] Add failing tests for independent worker progress, overlap with learning,
  exact partial budgets, in-flight save, restart, corruption, and worker failure.
- [x] Implement `AsyncTrainer` alongside the old synchronous comparator. Keep
  the frozen simulator and old trained model unchanged.
- [x] Verify pause/resume with actual L-line workers and measure restoration.
- [x] Compare synchronous/asynchronous collection from the same model with four
  workers and 100,000 accepted examples each; evaluate fixed final models on the
  same full nominal day without learning. This is a development comparison,
  not evidence of general superiority or the final long-duration study.
- [x] Run the full suite, exact frozen-baseline comparison, self-review, and
  save results plus remaining limitations. Single-agent execution per user.

Review focus: no worker-wide round barriers during normal training; at most one
reserved batch per worker; no dropped or duplicate accepted examples at save;
no continuation/checkpoint after worker failure; no claim of instantaneous
restoration or identical asynchronous scheduling across restarts.

## Observed checks

All 301 automated tests pass. Self-review and failure tests identified the need
to bound pipe writes and partial reads, not only waiting for a message; both are
now bounded and failed workers are cleaned up safely. The asynchronous fixed
budget run took 46.75 seconds versus 51.39 seconds for rounds. Actual four-worker
L restart retained state and outstanding work; verified replay took 5.09 seconds
for this short history. Both models completed 554/554 trips within one minute.
The frozen archive verified all 1,193 files and a new 24-hour reproduction matched
all compared records exactly. Full results: `runs/async_collection/REPORT.md`.
