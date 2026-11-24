# Several trains and passenger groups: tests and fixes

The main example uses three inbound trains, four connecting trains, and three passenger groups totaling 12 people. These are synthetic physical-train movements on independent approach tracks, chosen to isolate passenger queues rather than claim an MTA station capacity result.

## What happened

- The first two connecting trains are full. People remain waiting, including a group whose inbound train arrives after its intended connection has left.
- The third connecting train has three places. The earliest waiting group gets those places; everyone else keeps waiting.
- The fourth train boards the remaining nine people in arrival order. All 12 complete their onward journeys.
- Some people are left behind repeatedly. Their individual train encounters are now recorded separately from whether they caught their original intended connection.

See [the checkpoint counts and passenger timeline](multi_transfer_verified/README.md). The adjacent JSON files retain the passenger results, physical movements, and checkpoint summaries. Every checkpoint accounts for all 12 passengers, including groups still on their inbound train.

## Issues found and fixed

1. **A later full train was missing from the trace.** The engine retained the waiting passengers but only reported their first missed connection. It now records each suitable train that leaves them behind. A person still counts only once in the original-connection result; repeated encounters are separate timeline events.
2. **A longer minimum stop could overshoot its end.** Updating departure readiness did not wake the physical simulator at that new time. A test expected departure at second 950 but observed departure at the cutoff, second 1000. The bridge now schedules a wake-up whenever passenger service extends readiness. The test now departs at 950.
3. **Reordering inputs changed the last decimal places of passenger-time totals.** Time accumulation now uses a fixed passenger order. Reversed input order produces identical totals, passenger traces, and physical movements.

Each issue was reproduced by a failing test before the fix.

## Other checks

- A late connecting train opens for boarding at its actual arrival, not its scheduled time.
- Eight-person boarding begins at second 638 and finishes at 646. The train waits until 646 instead of departing at 640, and its next arrival reflects that six-second delay. Another group waits for the following train rather than extending boarding indefinitely.
- A cutoff while passengers are walking, waiting, and riding retains all of them.
- Twelve repeatable variations change arrival delays, group sizes, walking times, capacities, initial train loads, and boarding rates. They check passenger conservation, capacity, chronological boarding/departure, total elapsed passenger time, and physical occupancy.
- The main example checks physical train-body protection as well as track occupancy.

The full suite passed: **187 tests**, including **19 new multi-train tests**. The frozen archive verifier passed for all 1,193 files with unchanged SHA-256 `21c801b472e1f980d22a8e51b00e5c1fa395d705321c7b9217bf5fc39f098ce9`.

The fresh passenger-disabled 24-hour timetable run also matched the frozen reference exactly: 554 trip records, 22,645 stop records, 22,945 movements and protection waits, 995 assignments, 1,097 terminal/yard waits, and all five compared final-state/path JSON files. All 554 trips completed, all first departures were on time, and all final arrivals remained within one minute. See [the exact comparison](../mta_stage1/physical_results/multi_transfer_baseline_24h/reference_comparison.json).

## Reproduce

Use the project Python environment from the repository root. Output directories must not already exist.

```sh
rtk proxy python -m pytest mta_stage1/tests -q
rtk proxy python experiments/multi_transfer_scenario.py --output-dir /tmp/mta-multiple-transfers
rtk proxy python experiments/run_controller_interface.py timetable --output-dir /tmp/mta-multiple-transfer-baseline
```

This still tests one transfer location and one onward ride per group. Walking times and capacities are assumptions, boarding uses timed groups, and the fixture is not a shared-track congestion or full expanded-network test. No timetable, fleet assignment, platform choice, speed assumption, or frozen archive file was changed.
