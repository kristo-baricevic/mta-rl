# Small controlled disruption tests

Implement the user's approved next step in Stage 3.2, in the current checkout.

## Design

Use optional, deterministic stop orders for specified physical vehicles over fixed
time intervals. The same onset and end times apply to both controllers. Orders
can prevent departure or require physical braking while moving. They never
release occupied track, teleport trains, change schedules, or override an
independent emergency stop. Overlapping orders all have to clear before motion
is permitted. Future orders and clearing times are hidden from observations;
an active order is visible as a current permitted speed of zero.

Keep the existing 36-input model, actions, reward, and finite fleet. Continue
training a copy of the current checkpoint. Use a common timetable-controlled
warm-up to a short window surrounding the East 105 St incident. Include the
unaltered missed-departure situation and varied controlled holds in training.
Declare separate evaluation timings before training. The known incident is a
regression case, not unseen test data. Preserve the original checkpoint.

Alternatives: changing safety rules or forcing departures would conceal the
learned error; implementing a random network-wide failure generator now would
add scope before its deterministic event handling is checked.

## Implementation and checks

- [x] Add failing tests for interval boundaries, overlapping orders, physical
  braking, recovery, independent emergency stops, absent targets, hidden future
  times, and empty-scenario equivalence.
- [x] Add opt-in event handling in the physical engine and motion adapters;
  leave the default path unchanged.
- [x] Save a fixed training/evaluation scenario manifest; train a copied learner
  on the real L-line window, including the departure case. Record actions,
  delays, all requested stops, unfinished service, events, and safety audits.
- [x] Evaluate without exploration or updates on paired initial states. Report
  known-case and held-out results separately; do not select checkpoints using
  held-out outcomes. Use a modest fixed budget, with no claim of convergence.
- [x] Run relevant tests, reproduce nominal results, and verify frozen archive
  checksums. Review event and evaluation logic before reporting.

This does not finish Stage 3.2: random event generation, mileage-based failure,
seven-day state continuity, and later network-wide experiments remain.

## Completed checks

Corrected a reproduced observation bug: track already released behind a moving terminal train no longer makes its path appear blocked. Discarded the old replay buffer and restarted the bounded study. The corrected run is `runs/controlled_disruptions_v2`; affected development runs are excluded.

The five predeclared cases completed, plus a separately documented four-minute stop added to test recovery beyond the existing queue. The final model was not retrained or selected on evaluation outcomes. Full normal-day checks completed for both controllers. All 271 tests pass; the frozen nominal baseline reproduced exactly. Stage 3.2 as a whole remains partial.
