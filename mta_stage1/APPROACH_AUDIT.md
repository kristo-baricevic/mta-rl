# Why the 8 Av approach takes 88.53 seconds

Checked 22 November 2026. **The production timetable, operating parameters, movement paths and dispatch rules are unchanged.** All 20 baseline input/runtime hashes match the saved baseline. Sensitivity cases below change copies in memory only.

The main problem is an incompatible combination of research assumptions and the exact punctuality target. We imposed a provisional low crossover speed, whole-train clearance and terminal reservation rules, but did not establish that those assumptions can reproduce the 60-second published station interval. We then tried to improve that mismatch through dispatch changes. A dispatcher cannot remove a clear-track travel-time shortfall.

## Distance: no duplicated path or units error found

The crossover approach is **558.191 metres** from the assumed 6 Av stopping centre to the assumed 8 Av stopping centre. The straight approach is **557.682 metres**. Crossing adds only **0.509 metres**; extra distance does not explain the 41.56-second difference in minimum travel time.

Every segment was remeasured directly on the original projected track geometry using US survey feet × 1200/3937. The measured lengths match the movement inputs within 0.000001 metres. The crossover connector itself measures 71.015 metres. No backtracking, duplicate segment or feet/metres error was found in this path.

The stopping positions remain estimates, not surveyed stop markers. 8 Av's centre is 83.058 m along each track, adjusted only about 1.7 m from the projected station point to fit the assumed platform. 6 Av's centre is about 640.74 m along the track. Moving both train centres to the closest positions that still fit their **assumed** platforms shortens the path by 26.02 m and reduces travel time only to **86.15 seconds**. This does not validate the assumed platform edges, but it excludes a small within-platform stop-marker shift as the whole explanation.

## Speed: where the time goes

The model restricts the train's centre to 10 mph while any part of its 155 m clearance envelope is on the crossover. That makes the restricted centre-travel distance **77.5 + 71.015 + 77.5 = 226.015 metres**. This is not an extra 155 m of route distance; it is an existing part of the route assigned a lower speed.

| Part of the arrival | Distance | Time |
|---|---:|---:|
| Leave 6 Av, accelerate, then brake for crossover approach | 305.34 m | 30.58 s |
| Front approaches crossover; centre is still on track 2 | 77.50 m at 10 mph | 17.34 s |
| Centre crosses from track 2 to track 1 | 71.01 m at 10 mph | 15.89 s |
| Rear finishes crossing; centre is already on track 1 | 77.50 m at 10 mph | 17.34 s |
| Final movement and stop at 8 Av | 26.83 m | 7.39 s |
| **Total** | **558.19 m** | **88.53 s** |

The 10 mph portion alone takes **50.56 seconds**. Even instantaneous acceleration and braking, with the current speed limits, cannot complete the whole route in less than **67.17 seconds**. Acceleration tuning alone therefore cannot make it fit 60 seconds.

The existing 10 mph assumption came from a general diverging-switch rule, not a verified current Q13 restriction. The archived [2016 NYCT rulebook](https://www.twulocal100.org/sites/twulocal100.org/files/nyct_rules__regulations_2016_optimized.pdf), rule 2.39(h), allows a different posted speed; its CBTC rules also establish distinct operating authority. The rulebook does not supply the current local speed profile or its restriction boundaries. This audit does not establish what that local speed should be.

## Acceleration: calculation checked independently

The model uses acceleration **1.0 m/s²** and braking **1.1 m/s²**, matching its current configuration. An independent distance-grid calculation, checked first on a hand-solvable accelerate/brake example and a split-segment example, gives **88.53025047 seconds**. The engine gives **88.53025015 seconds**. Coarser and finer grids converge to the same result.

Speeds remain continuous across track-piece boundaries; the train does not stop at every segment. Terminal preparation is not included in the 88.53 seconds. No numerical integration error, hidden dwell or double-counted terminal preparation was found in this arrival calculation.

| Diagnostic change, not adopted | Arrival time | Interpretation |
|---|---:|---|
| Current inputs | 88.53 s | Reproduced independently |
| Use 150 m instead of 155 m for the speed envelope | 87.95 s | Only 0.59 s improvement |
| Upper configured acceleration/braking values: 1.2 / 1.3 m/s² | 85.68 s | Does not resolve mismatch |
| Double both rates to 2.0 / 2.0 m/s² | 79.58 s | Diagnostic only; still does not fit |
| Move stopping centres to shortest positions within assumed platforms | 86.15 s | Does not resolve mismatch |
| Hypothetical 15 mph crossover | 69.89 s | Not verified local authority |
| Hypothetical 20 mph crossover | 60.34 s | Not verified local authority; not a proposed fix |

There is a small conservatism/inconsistency: the movement builder uses the declared maximum 155 m train length for speed clearance, while the physical simulator uses a 150 m train. It should be parameterized consistently in a later input cleanup. It is not the cause of the 28.53-second shortfall. Removing whole-train clearance altogether would model a point train and is not a valid correction.

## Timetable: the 60 seconds was not invented by our parser

The raw archived GTFS rows for a scored trip give 6 Av at **08:01:00** and 8 Av at **08:02:00**. The copied input preserves both. The corresponding sampled outgoing trip has **08:02:30 → 08:04:00**, or 90 seconds. The raw file contains no platform assignment or separate `timepoint` field.

This proves faithful extraction, not route-specific operating feasibility. The [MTA feed documentation](https://www.mta.info/document/134521) distinguishes intermediate transit times from terminal arrival/departure times and notes that scheduled and actual tracks can differ at terminals. It describes the realtime feed, so it is context rather than proof that this static 60-second interval should be interpreted differently. The saved August operating records also mark 6 Av as a non-timepoint and 8 Av as a terminal timepoint; they are not a November working timetable. No timestamp has been shifted or relabeled to eliminate lateness.

## The short crossover conflict: exactly what is held

The two connector centre lines actually intersect in the source geometry. Incoming platform 1 and outgoing platform 2 movements therefore use a shared physical area. They are not independent parallel-track movements.

In the busy example, L003 begins its arrival at 08:38:00. L012 requests departure at 08:39:00, 60 seconds later:

| Relative time after L003 starts | What the current model says |
|---|---|
| 60.00 s | L012 requests its outgoing crossover path; L003 owns both crossover locks |
| 80.58 s | L003's rear clears its 71 m connector; the track 2 lock releases |
| 83.87 s | The broader track 1 reservation releases; L012 is permitted to start |
| 88.53 s | L003 finishes stopping at the platform |

The recorded wait is therefore **83.87 − 60 = 23.87 seconds**, not a mysterious dispatch pause. Its last **3.29 seconds** occur after the rear has left the connector because the research conflict zone extends further along track 1.

Those zones are hard-coded to offsets **170–340 m** on both tracks. They were not obtained from an actual interlocking release chart. The engine also reserves the terminal route before a train starts it, rather than allowing a train to approach an occupied switch under a continuously changing movement limit. Both choices can be conservative.

Leaving a connector's centre-line extent is not proof of sufficient clearance for another train: train width, the points where adjacent routes become safely separated, signaling and release rules matter. Consequently, **3.29 seconds is a measured model extension, not a certified removable delay**. Likewise, the whole 23.87 seconds must not be presented as a real MTA minimum wait. It is fully explained by the current model's reservations.

## Why using only the faster arrival platform is not a complete answer

With current rules, successive platform 2 arrivals need at least **224.60 seconds** between them: 120 seconds of preparation, 57.62 seconds for the departing train to release the next arrival's path, and at least 46.98 seconds for that next arrival. That is approximately **16 arrivals/hour** in steady operation, compared with 20 scheduled arrivals in the busiest hour.

This is a bound on our particular model: exclusive terminal-path admission, no additional platform-to-platform move, the current movement paths and preparation time. It is **not** the real terminal's capacity. It shows why simply routing everything into platform 2 cannot remove all lateness while retaining those assumptions.

## Finding and next evidence needed

The checked distance and motion arithmetic are internally consistent. What is wrong with our previous process is that we treated a provisional, conservative terminal model as if it had already been shown capable of matching every published time. It has not; the checks above show why dispatch tuning cannot meet the exact zero-delay target with this combination.

Before changing production settings, resolve or explicitly retain the uncertainty in (1) Q11/Q13 permitted speed and its boundaries, (2) terminal stop markers and approach profile, (3) crossover protection/release boundaries, and (4) the corresponding working-timetable timing points. These are the records identified by the existing records-request draft; no request was sent by this audit. This investigation did not recover a current local speed chart or calibrated R143 acceleration/braking profile.

Reproducible calculations and exact source rows: [audit.json](approach_audit/audit.json). Run `rtk proxy .venv/bin/python scripts/audit_8av_approach.py` from this package. The original research archive and the baseline inputs remain unchanged; the two independent arithmetic checks passed. No new full-day run is claimed because no operating setting was changed.
