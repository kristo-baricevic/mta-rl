# Speed-limit observation extension

Implement the user's requested observation review, fresh training and comparison.
Use the existing design/test-first workflow; no new approval or delegation is
needed for this authorized extension.

The v3 observation retains v2's seven fields and adds current speed limit,
upcoming limit changes and distances (six slots with explicit presence flags),
departure lateness, the task's next-arrival target, station-waiting state,
terminal-movement state, provisional-route indicator, current physical exit
availability, distance to protected track ahead, and phase distance/waiting.
Only published geometry/schedule and current physical state are read. Never call
state-mutating dispatch/coordinator methods from observations. Never encode a
recommended action, future actual clearance, or realized future arrivals.

Pending terminal routes can change with platform availability. Describe the
preferred route (first route when no preference), label it provisional when
alternatives exist, and refresh to the actual route after admission. Reject
profiles that exceed the fixed input capacity rather than truncate silently.

Keep v2 dynamics, rewards, action choices, timetable controller and safety rules
unchanged. Add an explicit observation version and checkpoint schema so old
seven-input models remain loadable in their original environment but cannot be
mistaken for new models. Use the same two hidden layers, fresh seed 7, and three
pre-scoring passes. Evaluate the final checkpoint, with no selection using the
scored day's results. Report one-seed limitations.

Tasks/checks:
- [x] Test current/upcoming limits before and after a boundary, reverse travel,
  absent slots, multiple routes and no mutation/future-data dependence.
- [x] Add pure planning observations and versioned learner dimensions/scales;
  test checkpoint mismatch rejection, replay and terminal-return dimensions.
- [x] Verify identical actions yield identical v2/v3 physical outcomes.
- [x] Fresh training and full-day timetable/RL comparison with station-level
  metrics, retained missing outcomes, saved input/source hashes and checkpoints.
- [x] Full tests, legacy reproduction and frozen checksum verification; document
  included information and remaining limitations.

Completed: 36 inputs include separate physical-clearance indicators for the
described route and any alternative. Fresh final training: 172,174 examples,
43,027 updates, three passes. Both policies complete 554/554 final arrivals within
one minute; average final lateness is 0.608 seconds for timetable and 0.962 for RL.
Worst intermediate lateness is 93.0 versus 137.263 seconds, respectively, so the
average does not establish equivalence. All 250 tests pass; frozen reproduction
is exact. See `runs/punctuality_v3/REPORT.md` for final evidence.
