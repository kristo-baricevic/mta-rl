**Latest dispatch results:** [Setup positioning and Myrtle waiting fixed](NOMINAL_DISPATCH.md). Both runs complete 554 trips; all final arrivals are within five minutes, with mean lateness of 20.76/14.75 seconds at 10/15 mph. Literal zero delay is not achieved. 90 tests pass. Earlier results below are historical.

# Following trains by spacing and stopping distance

Implemented and checked 22 November 2026.

## What changed

Trains on ordinary mainline sections can now move behind another train without waiting for the entire section to empty. At each update, the simulator finds the first occupied or reserved track ahead and plans movement that can still stop before it. It does not assume the train ahead will keep moving.

The train reserves the space it will travel during this update, plus its braking distance afterward. Its full 150 m body and the existing 25 m mainline spacing allowance remain protected. Braking distance is speed squared divided by twice the braking rate (1.1 m/s²). Movement follows analytical acceleration and braking curves, with protection recalculated at most one second apart. Existing events split an update at their actual time, so an unexpected stop at 35.3 seconds takes effect then.

All trains use the positions at the beginning of the update. Sections behind them are released only after every movement for that update has been planned and the rear has cleared. Stationary trains, reserved paths for other movements, and the required stop at the next station all limit movement. A blocked train can brake and wait between stations without advancing its trip or creating another train.

Crossovers, reversing movements and paths through switch areas still require an exclusive reservation and a clear exit. This local restriction is necessary: an early version let an arriving train enter the Canarsie switch area and trap the departing train whose platform it needed. A regression test now reproduces and prevents that deadlock. Open mainline sections use the new following rule.

The 25 m mainline track cells are retained, so the movement limit advances in small steps. This can produce changes in acceleration while following. It is a research approximation, not a reproduction of NYCT CBTC or a passenger-comfort model.

## Baseline results

The timetable, 25-train assignment, starting positions, minimum stops, 120-second terminal preparation, and both speed profiles are unchanged from the previous delay investigation.

| Measure | Previous 10 mph | New 10 mph | Previous 15 mph | New 15 mph |
|---|---:|---:|---:|---:|
| Requested trips completed | 554/554 | 554/554 | 554/554 | 554/554 |
| Mean arrival delay | 6.20 min | 3.17 min | 5.65 min | 2.71 min |
| Median arrival delay | — | 28.53 sec | — | 9.89 sec |
| Arrivals within five minutes | 416 (75.1%) | 465 (83.9%) | 421 (76.0%) | 472 (85.2%) |
| Largest arrival delay | 56.94 min | 42.38 min | 56.33 min | 41.15 min |
| Vehicles finishing duties and storage | 25 | 25 | 25 | 25 |
| Conflicting track reservations | 0 | 0 | 0 | 0 |

These are the same 24 scoring hours, with Sunday service beforehand and two hours afterward to finish existing requests. All requested trips stay in the results.

## Unexpected-stop and other checks

87 tests pass. The new cases cover following before the leader reaches its next station, a stationary obstruction, close following, opposing trains, three-train queues, mainline interaction with switch movements, terminal admission, deterministic insertion order, braking limits and smaller update intervals.

A separate validation script runs 12 emergency-stop cases:
- Updates at 1, 0.5 and 0.25 seconds.
- Stops at 35.3 seconds, while cruising, and 130.3 seconds, while approaching the destination.
- Normal maximum braking by the train ahead, and an intentionally extreme instantaneous stop.

Every following train stops without contact. The smallest space between train bodies is 25.318 m, above the 25 m allowance. This check evaluates the continuous relative-position curves at their boundaries and every possible interior minimum; it is not only a sampled collision check. Follower braking stays within 1.1 m/s². The instantaneous-stop case is a stress test, not a physical braking assumption for normal trains.

![Unexpected-stop stress test](rolling_investigation/emergency_stop.png)

The full 10 mph and 15 mph runs perform 2,194,522 and 2,168,709 stopping-distance checks respectively. Their minimum slack differs from zero only by floating-point rounding (less than 0.000000000003 m). The assertion tolerance is 0.0001 m. Continuous reservation histories show no conflicting ownership, and independent body-position checks at five-second intervals and motion boundaries show no unprotected body samples or invalid motion bounds.

Halving the full 10 mph run's update interval to 0.5 seconds preserves 554 completions and 465 arrivals within five minutes. Average delay changes by 0.045 seconds. Across individual trips, mean absolute arrival-time difference is 0.050 seconds, the 95th percentile is 0.293 seconds, and the maximum is 3.214 seconds. Fixture tests also use 0.25 seconds.

The emergency-stop hook is currently for active mainline following movements. It does not constitute the later general disruption model for failures during switch or reversing movements.

## Should the normal-service baseline have almost no delay?

Yes: a credible normal-service baseline should generally follow its timetable closely. Zero delay is not a result we should force by weakening physical protection or changing the requested trips.

The median trip is now close to schedule, but the long tail is still too large to treat this as a fully validated nominal baseline. Vehicle L023 accounts for the five worst 10 mph arrivals. Its first scored trip already starts 1,198 seconds late and ends 2,543 seconds late; that delay then carries into later duties. Its initial positioning and the subsequent dispatch conflicts need investigation. This evidence identifies the next case to inspect, not a complete explanation of the remaining delays.

We have not marked RL comparisons ready, calibrated actual MTA operating rules, or validated seven-day or 28-day physical runs.

## Reproduce and inspect

```sh
rtk proxy outputs/mta_stage1/.venv/bin/python -m pytest outputs/mta_stage1/tests -q
rtk proxy outputs/mta_stage1/.venv/bin/python outputs/mta_stage1/scripts/validate_rolling.py
rtk proxy outputs/mta_stage1/.venv/bin/python outputs/mta_stage1/scripts/run_physical_baseline.py --profile base_10mph
rtk proxy outputs/mta_stage1/.venv/bin/python outputs/mta_stage1/scripts/run_physical_baseline.py --profile comparison_15mph
rtk proxy outputs/mta_stage1/.venv/bin/python outputs/mta_stage1/scripts/run_physical_baseline.py --profile base_10mph --step-s 0.5
```

Implementation: [rolling movement](scripts/rolling_motion.py), [engine](scripts/physical_core.py), [baseline runner](scripts/run_physical_baseline.py).
Evidence: [before/after results](rolling_investigation/comparison.json), [12 emergency-stop cases](rolling_investigation/emergency_stop_validation.json), [step comparison](rolling_investigation/step_sensitivity.json). Previous code and results are preserved in rolling_investigation/before.
