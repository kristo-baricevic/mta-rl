# L–G transfer observations and passenger rewards

Implement the next bounded transfer-learning demonstration without changing
the frozen L-only controller, inputs, or archived results.

## Design

- Run the existing two-hour physical L–G demonstration. Select one connection
  per run, in either direction. Keep timetable movement control everywhere.
- At that connection's departure request, choose 0/20/40/60/80 seconds of
  deliberate holding. Boarding stays open during a hold. Safety protection
  remains in charge of actual movement, and committed boarding must finish.
- Observe approaching and waiting passenger counts, estimated walk remaining,
  onboard load, free places, next scheduled service, boarding rate, lateness,
  and receiving service. Before inbound arrival, use the published arrival;
  afterward use the declared walking estimate. Do not expose future actuals.
  These stress cases intentionally set transfer durations to finish near the
  selected departure: 475 seconds plus the chosen offset for L→G and 655 plus
  the offset for G→L. These are not measured walking times or a replacement
  for the prior 180/270/360-second input sensitivity cases.
- Reward negative passenger time after the decision: the existing tracked
  transfer journeys plus original riders on the receiving train through its
  next station. Original riders are separate from tracked transferring riders.
  A cutoff with unfinished riders is an invalid run, not a cheap success.
- Reuse the existing DQN learner with a distinct `transfer_v1` observation and
  action schema. This first test has one departure decision per episode:
  it tests passenger-based action selection, not long-term bootstrapping.
- Collect all five actions on 18 training cases. Train three initializations
  from those physical outcomes, 3,000 updates each. Evaluate without learning
  on eight different cases, comparing timetable departure and a waiting rule.
  The passenger combinations are different; the selected timetable connections
  are the same. This is not a test on new trains or service periods.
  The waiting rule uses the same observations and holds only when estimated
  saved waiting time exceeds added time aboard. It counts boarding duration,
  available places, and the next scheduled train; it assumes no later recovery
  of the departure delay. This rule was fixed before evaluation began.
  Do not tune settings using evaluation results.

## Checks and artifacts

- Test event ordering, physical departure gating, bounded holds, full trains,
  per-person costs, and rejection of incompatible checkpoint versions.
- Save train movements, stop times, passenger events, observations/actions,
  model files, paired passenger-time results, report, and graph.
- Check passenger conservation, boarding limits, physical protection, and
  actual movement timestamps. Separately compare a fresh L-only run exactly
  with the frozen baseline and verify its archive hashes.
- Report the simplified G corridor, assumed walking/load data, single controlled
  connection, and absent background demand on other trains explicitly.

Results are under [`runs/lg_passenger_rl_v2/`](../runs/lg_passenger_rl_v2/REPORT.md). The initial
80 physical outcomes from `runs/lg_passenger_rl_v1/training.json` are retained
and reused. Before any evaluation, the design was extended with two training
cases whose transfer finishes 110 seconds after departure, outside the holding
limit. These add ten physical outcomes. The eight test cases are unchanged.

## Verification

The complete suite passes: 316 tests. The first full-suite attempt encountered
an existing asynchronous-worker startup timeout while the baseline and two
simulation collectors were running; that test passed separately, and the next
complete suite passed without a timeout change. A fresh 24-hour L-only run
matches every compared frozen record exactly. All 1,193 archive files verify
unchanged. The waiting rule also has a regression check for passengers already
waiting at the platform at departure time.

## Completed comparison

Collected 90 physical outcomes, trained three independent model initializations
for 3,000 updates each, and completed all 40 evaluations (eight cases × five
controllers/models). Compared with timetable departures, RL saved 11.73 minutes
per case on average, summed across passengers; the passenger-cost rule saved
17.66. The rule was better than each of the three models. Some models held when
the group was already boarding, when the train was full, or for too little time
to catch the connecting group. These are scored policy errors, not omitted runs.

All tracked journeys finished. Saved checkpoints reproduce all reported model
actions, actual train departures respect the selected holds, and paired runs
have identical initial fleets and passenger walking-start times. The final
complete suite passed all 316 tests in 112.61 seconds. The original 1,193-file
archive and detailed 24-hour reference comparison both remain exact.

This pilot does not establish a benefit over the simple waiting rule. The
models still miss best measured choices on some training cases as well. Broader
training and a fresh evaluation set are needed before drawing conclusions about
repeated transfer control or the final multi-day studies.
