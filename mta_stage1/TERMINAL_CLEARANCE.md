**Historical comparison:** The clearance fix remains active. See [the subsequent yard/platform coordination and current results](TERMINAL_COORDINATION.md).

# Terminal delay investigation — 22 November 2026

The first improvement from the new investigation is implemented: trains now release a junction after their rear clears the part of the track they actually use. The previous calculation sometimes followed an unused continuation of that track, keeping the junction blocked during a later yard reversal.

This fixes a simulator defect. The timetable-aware terminal planner is still pending; this change does not claim to implement it.

## Measured results

Both runs use the same published passenger timetable, synthetic vehicle assignments, 25 trains, initial positions, speed assumptions and preparation times as before. Only the switch-clearance calculation changed in the runtime/input hashes.

| Measure, 554 requested trips | 10 mph before → after | 15 mph before → after |
|---|---:|---:|
| Mean final-arrival lateness | 20.76 → 12.65 s | 14.75 → 6.67 s |
| Final arrivals with no positive lateness | 314 → 384 | 325 → 351 |
| Final arrivals within one minute | 511 → 535 | 517 → 544 |
| Final arrivals within five minutes | 554 → 554 | 554 → 554 |
| Largest final-arrival lateness | 280.75 → 277.56 s | 296.63 → 259.48 s |
| First departures within one minute | 501 → 522 | 504 → 528 |
| First departures within five minutes | 553 → 553 | 553 → 553 |
| Mean first-departure lateness | 15.18 → 8.94 s | 14.00 → 6.83 s |

All requested trips finish, all 25 trains finish their programs and storage, and no requests remain pending. This is not a zero-delay result. One first departure in each run is still more than five minutes late.

## What caused the unnecessary wait

A terminal switch covers a defined interval along a track. A train moving to the yard leaves that track partway through the interval. The old calculation projected the entire interval onto the train's movement, including track it would never traverse. In a Canarsie yard entry this kept the terminal switch reserved even after the full train was in the yard access track.

The corrected calculation first restricts the interval to the part the train uses, then adds the train's rear-clearance distance. Train length, spacing, stopping distance, speed limits and the requirement for a clear exit remain enforced. Resources needed by later phases of the same reserved movement remain protected.

The three largest pre-fix Canarsie arrival waits coincided with yard parking movements. Their initial blocking snapshots also show platform occupation and departing trains: the defect explains part of the waiting, not every second of those delays.

## Checks

- 94 tests pass. Three new regressions failed before the fix: leaving a junction in either direction, and actual Canarsie yard-entry paths retaining the terminal switch unnecessarily.
- An additional check covers body protection around segment and clearance boundaries for all base-profile research movements.
- Both full-day runs have no conflicting reservations, uncovered body samples, invalid motion bounds or stopping-distance assertion failures. Body checks sample trajectories and motion boundaries; they are not proof of real railway operating safety.
- A full half-second base run also completes all 554 trips. Its mean final lateness is 12.6446 seconds, compared with 12.6491 seconds at one-second steps. Exact per-trip differences are saved in `terminal_investigation/step_sensitivity.json`.
- Paired runtime/input hashes differ only in `scripts/physical_core.py`. No passenger schedule, vehicle assignment or operating input was edited.

## Remaining terminal work

Of the 19 base-profile trips ending more than a minute late, 14 gain their largest delay at Canarsie or southbound East 105 St. Two gain it on the first northbound leg out of Canarsie; three at 8 Av. The comparison profile has ten trips more than a minute late, all with their largest increase around Canarsie or East 105 St.

One important case is L017's 17:50 Canarsie departure. Its yard exit waits 256 seconds before starting. It reaches the platform at 17:51:46, completes the required preparation, then encounters another departure wait. It departs 325 seconds late. Shortening a switch hold does not solve this platform-and-yard scheduling conflict.

The next change should coordinate yard exits and terminal platform use against upcoming departures. Keep the current fleet assignment initially so that the effect of the planner can be measured separately. Test competing arrivals, departures and yard movements, including cases where a chosen movement is delayed. Do not change the timetable or claim zero delay based on a five-minute threshold. Seven-day and 28-day validation remain open.

## Evidence

- [Before/after measurements](terminal_investigation/comparison.json)
- [Every base-profile trip's delay growth and recovery](terminal_investigation/base_10mph_trip_delays.csv)
- [Every comparison-profile trip's delay growth and recovery](terminal_investigation/comparison_15mph_trip_delays.csv)
- [Pre-fix blocking snapshots](terminal_investigation/blocking_snapshots_before.json)
- [Smaller-step comparison](terminal_investigation/step_sensitivity.json)
- [Changed runtime/input hashes](terminal_investigation/changed_inputs.json)
- [Regression tests](tests/test_route_clearance.py)

The stop-level Parquet reports record where lateness increases and recovers, plus measured waits before movement. Those are overlapping descriptions, not amounts to add together. Each trip's increases minus recoveries are checked against its final lateness. Blocking snapshots are single observations per qualifying request, not complete histories of every cause.

Reproduce with the baseline runner for both profiles, then `scripts/report_terminal_delays.py`. The observer `scripts/trace_terminal_delays.py` reruns the current base model and records new blocking snapshots; the saved pre-fix snapshots remain separately named.
