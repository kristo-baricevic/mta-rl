**Current nominal baseline:** [Dispatch fixes and exact punctuality](NOMINAL_DISPATCH.md). All 554 final arrivals are within five minutes in both profiles; zero delay is not claimed.

**Current baseline:** [Spacing and stopping-distance following](ROLLING_PROTECTION.md) replaces the whole-section rule on open mainline sections. Current results and limitations below supersede earlier reports.

**Updated 22 November:** [Delay investigation and fixes](DELAY_INVESTIGATION.md) supersedes the first physical baseline results. The fixed fleet assignment now prefers recent eligible arrivals; terminal locks and positioning timing have been corrected.

# L-only physical simulator and timetable baseline

Implemented 21 November 2026. This is the first physical L-only baseline, using the saved November timetable and the labeled operating assumptions. It replaces the earlier no-conflict timing estimate as evidence of simulated service performance.

## What runs

All 24 L stops and five stopping patterns are retained. The same 25 vehicles perform their assigned trips. The revised offline assignment prefers the most recently arrived eligible vehicle; it remains fixed during execution. Late arrival delays the vehicle's next trip; no new train is created to cover it. Trains accelerate, brake, stop, and wait for their departure time and available track. The timetable rule selects the slowest of four speed settings that could reach the next stop on time without traffic; otherwise it requests maximum permitted speed.

Both 8 Av and Canarsie use their prescribed platform and crossover paths. Myrtle short turns enter and reverse on the middle track. East 105 starts require actual empty positioning. Yard entries, exits, long breaks, and final storage also occupy track. A vehicle cannot leave from a different terminal berth without a physical movement.

The first comparison scores 24 hours beginning 16 November 2026, with Sunday service beforehand to establish the starting conditions and two extra hours afterward for already requested trips to finish. The finish period introduces no new passenger trips. Empty movements needed to store the trains continue. The count of 554 includes every trip requested within the scoring period, including requests from the previous service day that depart after midnight.

## Protection and movement assumptions

- A train is 150 m long. Mainline track is divided into 25 m sections with a total 25 m spacing allowance between trains. Yard sections are 5 m with a total 10 m allowance, consistent with the saved storage positions.
- On open mainline sections a train reserves its next update of motion plus braking distance, full body and spacing allowance. Junction paths retain exclusive reservations with a clear exit. Sections behind a train are released only after its rear and spacing allowance clear them.
- Track-specific conflict groups prevent simultaneous conflicting movements while allowing straight movements on separate tracks. Yard branch contacts come from track endpoints touching their parent track, not arbitrary crossings on the map.
- Local moves with a reversal reserve all their phases before starting. Terminal preparation happens before acquiring future track, while the train continues to occupy its actual position.
- Base crossover speed is 10 mph; comparison speed is 15 mph. Terminal preparation stays 120 seconds in both. Mainline cap is 20 m/s, yard cap 5 m/s, acceleration 1 m/s² and braking 1.1 m/s². Station stops last at least 10 seconds.
- Long empty trips are split at station positions and stop there to release local track sections. These stops are a conservative implementation choice.

This protection model is deliberately simpler than actual L-line CBTC. Junction reservations, discretized track positions and conservative braking limits can still reduce capacity. It has no measured gradients, actual signal-speed profiles, passengers, disruptions, or learned control. These runs do not establish real MTA capacity or operating permission.

## Results

| Measure | 10 mph base | 15 mph comparison |
|---|---:|---:|
| Requested trips | 554 | 554 |
| Completed by end of finish period | 554 | 554 |
| Arrived within five minutes of schedule | 554 (100%) | 554 (100%) |
| Mean final arrival delay | 20.76 sec | 14.75 sec |
| Largest final arrival delay | 280.75 sec | 296.63 sec |
| Vehicles finishing their duties and storage | 25 | 25 |
| Conflicting track reservations | 0 | 0 |

Completing every trip is not the same as keeping the timetable. Faster crossovers improve mean delay by about 6 seconds, but do not remove the delays. The earlier no-conflict estimate omitted competition for track and substantially understated them. We must examine capacity assumptions and where trains wait before using this as the reference for RL comparisons. We have not changed the published requests to make the result look better.

## Validation and fixes

The full suite passes 90 tests. The original physical tests cover hand-calculated acceleration/braking, occupied exits, rear clearance, competing requests, physical reversal with preparation, waiting without jumping position, clearing initial Myrtle storage, yard branch clearance, and prohibiting new vehicles after simulation starts.

Every reservation interval is checked for conflicting ownership. A separate body-position check samples each movement every five seconds and at every acceleration/cruising/braking boundary, checking that its occupied sections belong to that train. Both runs have zero failures. Smaller 1, 0.5 and 0.25 second sampling intervals are checked on fixtures. Motion within each update uses analytical equations. The rolling model also has a full-day comparison using 1 and 0.5-second protection updates, described in ROLLING_PROTECTION.md.

Review found and fixed:
1. Terminal preparation unnecessarily locking unoccupied future track.
2. Initial Myrtle trains blocking Sunday short-turn service.
3. East 105 positioning performed hours too early, occupying the mainline.
4. Mainline-sized yard sections falsely blocking exits from neighboring storage tracks.
5. A final empty train waiting for occupied Canarsie berth 1 while berth 2 was free.
6. The engine allowing a new vehicle to be added after operation started.

The previous whole-section baseline had an exact repeat; the new mainline model is additionally checked with a full 0.5-second run. Both saved run manifests match the current inputs and simulator code. The original 126 source-manifest files remain unchanged. Saved run folders include trip records, stop times, movement times, protection waits, final positions, completion checks, and hashes of the inputs and simulator files. Waiting totals include setup and Sunday service; use the scored trip records for the 24-hour service measures.

## Run and inspect

From the workspace root:

```sh
rtk proxy outputs/mta_stage1/.venv/bin/python -m pytest outputs/mta_stage1/tests -q
rtk proxy outputs/mta_stage1/.venv/bin/python outputs/mta_stage1/scripts/run_physical_baseline.py --profile base_10mph
rtk proxy outputs/mta_stage1/.venv/bin/python outputs/mta_stage1/scripts/run_physical_baseline.py --profile comparison_15mph
```

Implementation: [physical engine](scripts/physical_core.py) and [L timetable runner](scripts/run_physical_baseline.py).
Results: [10 mph](physical_results/base_10mph_24h/summary.json) and [15 mph](physical_results/comparison_15mph_24h/summary.json).

## What remains in Stage 2

The requested L-only physical baseline is implemented and exercised for one day. Full Stage 2 remains open: the shared reset/step interface for learning, decisions every 20 seconds and the general disruption interface (a mainline emergency-stop hook is now tested), a separate depart-when-allowed baseline, passenger transfers, and expanded-service operation are not implemented here. Seven-day and 28-day physical runs have not been validated. The current conservative capacity assumptions and substantial baseline delays need review before learning comparisons. Actual MTA terminal rules remain unconfirmed.
