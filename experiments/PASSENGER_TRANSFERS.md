# Passenger transfer engine: first working example

**Update:** The initial standalone implementation below now has an optional [live connection to the physical train simulator](LIVE_PASSENGER_TRANSFERS.md). That report records the new tests, limitations, and exact frozen-baseline comparison.

This component follows passengers between trains. Train punctuality alone cannot tell us whether people catch their connections or get left behind by full trains. Passenger results will let us test whether a control decision actually improves their journeys.

## What works

Passengers start after getting off their first train, walk to the connecting platform, wait, and board an eligible train if there is space. Boarding takes time. Passengers who miss their intended train wait for a later train serving their destination. A group splits if only some people fit; everyone remains counted.

Getting off the connecting train at the destination completes the modeled journey. Without a supplied destination arrival, passengers remain onboard and unfinished in the results. Catching a connection and completing a journey are separate measures.

The engine records walking, waiting, boarding, onboard, and alighting time separately. Each second belongs to exactly one of these categories. Unfinished passengers remain in the results at the end of a run.

## Examples and checks

See [the four saved examples](passenger_transfer_demo/README.md) for event-by-event timelines and adjacent JSON files for inputs and results:

- A two-minute walk followed by a train departing three minutes later: connection caught.
- A connecting train leaves before the walk finishes: passenger waits for the next train.
- Five people, two available spaces: two catch the connection and three wait for the next train.
- A full train: all five wait for the next train.

Additional tests cover seats freed by people getting off, arrival exactly at departure time, boarding already underway when departure is requested, cancellations, trains skipping the destination, the last train of the day, stable queue order, minimum stops, invalid inputs, and passenger-time totals after groups split. Running a scenario in several time chunks gives the same results as running it all at once.

Validation on 2026-11-23: all 161 tests in `mta_stage1/tests` passed, including 24 passenger tests. All four saved examples were regenerated successfully. The existing full-day railway baseline was not rerun: this addition does not change its execution path.

Reproduce from the repository root (use the project's Python environment for pytest):

```sh
rtk proxy python3 experiments/passenger_transfer_demo.py
rtk proxy python -m pytest mta_stage1/tests/test_passengers.py -q
```

## Explicit assumptions and remaining work

- This is a standalone component with supplied train visits, not yet connected to the live physical simulator. No train movement, controller, frozen timetable, or frozen baseline file was changed for this addition.
- Example walking times, capacities, and one-person-per-second boarding/alighting rates are synthetic. They are not measured MTA values.
- A group shares its walking time. Boarding happens in timed groups: all members of a committed group finish before departure, and new groups cannot start once departure is requested. Group size therefore affects departure delay; this simplified rule needs review before realistic passenger-demand experiments.
- People already onboard count against capacity but are not included in the tracked transfer groups' journey totals. People getting off free space before boarding starts.
- At the same time, walking can finish before the departure request, but that request prevents new boarding from starting. Boarding already underway may finish. Queue ties use stable group IDs.
- Passengers keep their specified intended connection, then use a later suitable train if they miss it. This is not a route-choice model.
- A late departure shifts supplied destination arrival times by the same amount. The physical simulator must determine those times when the components are connected.
- Remaining work includes that connection, multiple transfer legs, real platform/walking inputs, passenger demand, and checks under large sustained queues. Task 2.3 is partially implemented, not complete.

Frozen archive verification passed for all 1,193 files; its SHA-256 remains `21c801b472e1f980d22a8e51b00e5c1fa395d705321c7b9217bf5fc39f098ce9`.
