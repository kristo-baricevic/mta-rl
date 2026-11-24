# Passenger transfers connected to physical trains

The timetable controller can now run with an optional passenger component. Actual train arrivals start transfers, open the connecting train for boarding, and trigger passengers getting off at their destination. Departure stays under the physical simulator's track and speed rules. If people are already boarding when departure is requested, the train waits for them to finish. New boarding cannot start after that request.

## Simple demonstrations

The small two-track test uses physical train movements, not supplied arrival times. A passenger walks for 120 seconds after the inbound train arrives, boards the connecting train, and completes the journey only after that train physically reaches the destination and the passenger gets off. A second case starts five-person boarding at second 298; boarding finishes at 303, so the physical train's departure changes from 300 to 303. Other cases check arrival exactly at departure, capacity, repeatable reset, and the inbound train waiting for people to get off.

The [L-line example](../mta_stage1/physical_results/live_transfer_verified/passengers.json) uses real timetable trips and simulated movements at L03S. Five passengers leave one train, take an assumed five seconds to get off, and walk for an assumed two minutes. The intended train has two available places. Two people catch it; three wait for a later train; all five complete their onward ride. Assertions match passenger departure and destination times to physical movement records.

This same-line transfer is deliberately artificial: it tests the connection between components without claiming that a passenger should change between these trains. It does not yet represent an L-to-another-line journey.

## Frozen baseline comparison

With the optional passenger component disabled, a new 24-hour timetable run reproduced every compared reference record exactly:

| Record | Rows | Match |
|---|---:|---|
| Trips | 554 | Exact |
| Stops | 22,645 | Exact |
| Movements | 22,945 | Exact |
| Track-protection waits | 22,945 | Exact |
| Train assignments | 995 | Exact |
| Terminal and yard waits | 1,097 | Exact |

Final positions, terminal claims, dispatch deferrals, protection rules, and resolved paths also matched. All 554 trips finished; all first departures were on time; 552 final arrivals were within 30 seconds and all 554 within one minute. Mean final lateness remained 0.4158 seconds, maximum 49.4337 seconds.

See [machine-readable comparison](../mta_stage1/physical_results/passenger_integration_baseline_24h/reference_comparison.json). The comparison verifies the saved reference's hashes before running. The separate frozen archive verifier also passed for all 1,193 files; its SHA-256 remains `21c801b472e1f980d22a8e51b00e5c1fa395d705321c7b9217bf5fc39f098ce9`.

## Implementation and validation

- `live_passengers.py` connects physical stop events to the passenger engine, delays departures for boarding/alighting already underway, and exports passenger results with links to physical events.
- `RailEnvironment` accepts a `passenger_factory` so reset constructs fresh passenger state. It advances to passenger events as well as railway events, without changing the default passenger-disabled execution path.
- `LBaseline.program` reports actual arrivals and stop readiness through optional callbacks. No speed limits, train assignments, platform choices, or timetable inputs were changed.
- All 168 tests passed, including seven live integration tests and the 24 existing passenger tests. A review caught and fixed the need to hold the inbound train until the supplied getting-off time finishes; a test reproduced the failure before the fix.

Reproduce from the repository root using the project Python environment and new output directories:

```sh
rtk proxy python -m pytest mta_stage1/tests -q
rtk proxy python experiments/live_transfer_demo.py --output-dir /tmp/mta-live-transfer-example
rtk proxy python experiments/run_controller_interface.py timetable --output-dir /tmp/mta-baseline-comparison
```

## Scope and assumptions

This integration supports one transfer location and one onward ride per passenger group. Walking times, group sizes, train capacities, and getting-on/off rates are supplied research assumptions. Inbound journey time before the group finishes getting off is outside the reported transfer-time totals. Existing passengers count against a supplied connecting-train capacity; they are not individually followed through the whole network.

Boarding remains grouped: the whole committed group finishes before departure. Group size can therefore affect delay and must be reviewed before realistic demand experiments. The first live example requires intermediate stops; terminal boarding, multiple successive transfers, cancellations, realistic demand, and other subway lines remain future work. The frozen baseline is retained as the passenger-disabled reference; passenger-enabled runs may legitimately differ when boarding takes longer.
