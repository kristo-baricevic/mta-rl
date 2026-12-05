# Small L-line disruption experiments

This extends Stage 3 with temporary stop orders and a short training comparison.
It preserves the frozen nominal baseline. Results and the performance plot are
in [the saved report](../runs/controlled_disruptions_v2/REPORT.md).

## What is simulated

A named train receives an instruction to stop for a specified interval. At a
station, it cannot depart. While moving, it brakes at the existing physical
rate and continues to occupy/protect its track. It may resume when every active
order has cleared. A separate emergency stop still takes precedence.

These are controlled operating interruptions, not claims about real breakdown
durations. They do not close track, create a synthetic occupying train, or
modify platform assignments. An order aimed at a train that is not in passenger
service is logged as not applied; the experiment rejects such a run.

Both controllers get the same vehicle and start/end times for each order.
Future events and clearance times are hidden. The active restriction appears
as a current permitted speed of zero in the existing 36-input observation.
That is a braking instruction, not an instantaneous change to physical speed.

## Training and evaluation

`run_controlled_disruptions.py` continues a copy of the existing v3 checkpoint
for five fixed 30-minute passes. They include the actual East 105 St departure
case twice, a departure hold, a moving stop, and overlapping orders. The
learning rate is 0.0001 and exploration is 20%; the existing reward is unchanged.

An observation bug found during development was corrected before the reported
run: a moving terminal train checks only the route still ahead, so another
train on already released track behind it cannot make that route appear blocked.
The old replay buffer was discarded before continued training. No physical
protection rule changed, and the affected development runs are excluded.

Each pass and evaluation shares a timetable-controlled warm-up to 10:07:10 on
November 16. The starting positions, pending trips, movement states, and track
reservations have the same recorded hash. This makes a controlled local test;
it does not evaluate the learned policy over the entire day.

A separate normal full-day check was also run with the final checkpoint and
the comparable timetable controller. Both completed all 554 trips within one
minute of schedule; their mean final lateness was 0.638 and 0.608 seconds,
respectively. The original frozen baseline also reproduced exactly.

After training, weights stop changing and actions have no exploration. The
known departure is checked again, alongside four held-out timings. The latter
are limited variations of the same traffic situation, not independent days.
The final checkpoint is fixed by the training budget, not selected using these
test outcomes. The known departure remains a training-case regression check.

After the primary cases, a separate four-minute stop was added because the
shorter stops cleared before the existing queue. This used the same fixed model
without more training. Its separate manifest records why and when it was added;
it is not represented as part of the original predeclared test set. Run it with
`run_long_stop_check.py <completed-run-directory>` before generating the report.

All scheduled station stops in the window remain in the accounting. Unfinished
stops are reported separately and contribute a minimum accumulated lateness;
they do not quietly disappear from the results. Actions, observations, actual
event applications, and stop outcomes are saved for inspection.

## Run

From the repository root with the existing learner environment:

```sh
rtk proxy .venv/bin/python -m pytest mta_stage1/tests/test_controlled_disruptions.py -q
rtk proxy .venv/bin/python experiments/run_controlled_disruptions.py --output-dir runs/new-controlled-tests
rtk proxy .venv/bin/python experiments/report_controlled_disruptions.py runs/new-controlled-tests
rtk proxy .venv/bin/python experiments/run_controller_interface.py timetable --output-dir runs/new-baseline-check
```

The trace runner never changes the source learner or reference result files.
Use a new output directory. The learner and simulator tests require the pinned
learner dependencies; plotting also uses the project's existing matplotlib.

Stage 3.2 remains partial: random event rates, mileage failures, infrastructure
closures, announcement delays, and seven-day continuous-state checks are still
future work. This one-seed development run is not evidence of general superiority
over the timetable controller or of a benefit specifically caused by disruption
training; that needs broader and equal-budget training comparisons.
