# Departure holding and terminal speed control

Goal: execute the user's approved extension without changing the frozen baseline.

Design: an opt-in `punctuality_v2` environment retains the five speed actions.
Action zero holds a pending departure without reserving its route. Once moving,
zero requests physical braking. All service approaches, including multi-segment
terminal paths, accept updated speeds every 20 seconds. Empty/yard moves remain
scripted. Routes, track reservations, station minimum stops, speed limits,
acceleration and braking remain enforced. No early departures.

Terminal motion reserves the same complete route before starting, then releases
track only after the rear clears it. A dynamic speed plan handles local speed
limits and braking before slower sections. Mandatory phase pauses/reversals stay.
Legacy engine behavior remains the default. Both RL and a timetable policy run
on the same opt-in physical model for a fair comparison; the frozen reference is
reported separately and verified unchanged.

Reward: +1 per reached stop; subtract one reward point per minute of lateness for
each scheduled departure and arrival. Charge overdue time as it passes, including
unfinished events, so never departing cannot avoid the penalty. Early arrivals
are not penalized, but early departures remain forbidden. This is a proposed
punctuality objective, not the original German reward.

Implementation/checks:
- [x] Add dynamic terminal motion and opt-in engine hooks; test speed changes,
  braking, local speed limits, progressive clearance and conflicting moves.
- [x] Extend the optional environment for holds, observations and dense reward;
  test held departures, arrival/departure penalty arithmetic and no early starts.
- [x] Train fresh single-worker DQN on pre-scoring service only; preserve original
  checkpoints. Use a declared bounded budget and save settings/checkpoints.
- [x] Evaluate learned and timetable policies on identical v2 inputs; retain all
  requested trips and intermediate stops, including missing outcomes.
- [x] Run full tests, reproduce legacy timetable results, verify frozen archive,
  document findings and remaining limitations without treating debug runs as
  experimental policies.

Alternatives considered: changing legacy terminal behavior globally would break
the frozen comparison. Letting RL bypass reservations would violate the task.
The opt-in extension supports new control while preserving the reference.

Review focus: stopping on switches must retain protection; lower speed commands
must brake rather than teleport; phase boundaries must respect pauses and local
speed limits; unfinished trips must retain penalties; old checkpoints must not
silently be evaluated as v2-trained models.

Outcome: 240 tests pass. Legacy timetable records reproduce exactly. Both v2
policies complete 554/554 scored trips within one minute; average final lateness
is 0.61 seconds for timetable and 7.79 for RL. See
`runs/punctuality_v2/REPORT.md` and `experiments/PUNCTUALITY_V2.md` for evidence,
reward details, remaining fixed decisions, and comparison limitations.
