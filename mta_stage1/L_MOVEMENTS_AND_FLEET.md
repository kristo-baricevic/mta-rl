**Assignment revised 22 November:** The [delay review](DELAY_INVESTIGATION.md) replaces oldest-arrival preference with most-recent-eligible-arrival preference. Fleet size, initial duties and positions, timetable and physical paths are retained.

**Current update:** [10 mph base, 15 mph comparison and first timetable timing run](TIMETABLE_BASELINE.md). Preparation remains 120 seconds. Earlier 5 m/s crossover settings and 22.69-second shortfalls are historical; the new maximum is 28.53 seconds. Physical simulation checks remain open.

# L turnbacks, positioning and finite fleet

**Speed-rule follow-up:** [8 Av source review and sensitivity results](EIGHTH_AV_SPEED_REVIEW.md). Published rules were found, but a current local crossover speed chart was not. The 5 m/s setting remains an unverified research assumption; it must not be described as a confirmed conservative MTA limit. The 22.69-second mismatch is the crossover arrival; the crossover departure is 2.55 seconds short under the same assumptions.

**The remaining L operating-input definitions are supplied.** They use real track geometry and explicitly assumed operating rules. We now have prescribed terminal and Myrtle movements, empty trips into East 105 St, 25 named vehicles, their initial positions, and an assignment for every requested trip.

This completes the requested input-definition work, not a successful simulation. Current MTA movement permissions have not been established. Joint switch timing, queues, initialization and actual timetable performance still need Stage 2 tests. Expanded-system inputs remain unfinished.

## Prescribed movements

| Requirement | Defined behavior |
|---|---|
| 8 Av and Canarsie reversals | Reserve a physical berth before arrival. Stay in that berth to reverse, then use its matching departure path. Use existing crossovers when needed; never change tracks while standing at the platform. |
| Myrtle short trips | Leave the southbound platform through Q317, enter the middle track, clear the switch with the entire train, stop, reverse and return on Q2 to the northbound platform. |
| East 105 St starts | Position an existing train there without passengers. It comes from Canarsie or continues empty from Myrtle to Canarsie and reverses. Initial vehicles have positioning instructions too. |
| Long Canarsie waits | Use a numbered yard berth when available. Yard entry/exit includes the access-tail reversal where needed. That tail is a maneuvering space, not extra parking. |
| Delayed reuse | Keep the assigned vehicle. Its next duty waits for actual arrival, repositioning and preparation. No replacement train appears automatically. |

There are **96 prescribed paths**, including alternatives for the 20 numbered yard berths. They are dispatcher instructions, not additional RL route choices.

[Movement inspection map](maps/l_operating_movements.png)

## Physical checks

Every path uses named pieces in the saved track geometry. Pieces meet within 0.25 m, and junction-angle checks reject instantaneous U-turns. Reversals are separate phases with a pause at a defined stopping position. Offsets describe the **train centre**, in metres along a named track piece; the simulator must track the entire train body across switches.

The two disconnected Q3/4 pieces remain separate. One is near 8 Av; the other is near Myrtle. The Myrtle reversal position lets a 155 m train clear Q317 by 25 m. A second non-overlapping Myrtle position is used for initialization; ordinary short-turn service uses the specified first position.

Twenty numbered yard tracks fit a 155 m train beyond their last branch, with the declared clearances. The shorter track 23 is excluded. Parking beyond the last branch keeps access to neighboring tracks clear. Access paths through Y3 and Q821/Q823 include a reversal when needed rather than treating a touching line as permission to turn sharply.

Terminal variants **replace** the first or last mainline section. They must not be appended to it and traversed twice. Direction-coded passenger stop IDs identify service; they do not force a train into a different physical terminal berth after arrival.

## Fixed fleet and dates

The plan uses the **November GTFS feed for service dates November 16–December 13, 2026**. It preserves all **14,748 requested L trips**, including shorter trips. Another **446 Sunday trips on November 15** provide warm-up duties, selected from the saved calendar.

The fixed fleet is **25 vehicles, L001–L025**, all present before setup. This is a synthetic development assignment, not an observed MTA fleet or proof of the smallest possible fleet.

The assignment prefers reuse at the same terminal, with time for the required transition. Connections between duties, including warm-up, are:

| Connection | Count |
|---|---:|
| Same-terminal reversal | 14,493 |
| Canarsie → East 105, empty | 448 |
| Myrtle reversal | 171 |
| Myrtle → Canarsie → East 105, empty | 57 |

Two further East 105 starts are first duties of vehicles already in the initial fleet. Their initial-positioning records supply the empty movements; no train is created at East 105.

Each trip has exactly one vehicle. Its scheduled duties do not overlap, and linked duties have enough time for the declared clear-track transition allowance. These checks exclude queues and competition for switches. August vehicle-chain evidence was not silently attached to November trips.

### Initial positions and storage

All 25 initial vehicles have explicit positions: 20 in numbered Canarsie yard berths, two in Canarsie's platform berths, one in the separate 8 Av storage track, and two in non-overlapping Myrtle middle-track positions. Each fits the declared train-length range. The yard access tail remains clear.

Remote Monday-duty vehicles transfer to Canarsie during Sunday warm-up after receiving route and destination reservations. At Myrtle, the farther train leaves first for the southbound transfer. Their first-duty records include any subsequent empty movement to East 105.

Setup starts two hours before the first Sunday request. Stage 2 must prove that setup and warm-up work with the fixed vehicles and resource limits. Train positions, occupied tracks and queues persist into November 16; there is no midnight reset. Score by actual timestamps, since service-date tables include after-midnight trips.

Full yards or platforms cause protected waiting, not extra capacity. The saved layover count is a **partial pressure check** for same-station pairs. It does not certify initial/final parking, positioning or total storage occupancy.

## Assumptions and a known timing limit

The research model explicitly assumes permission to use these paths with exclusive protection of conflicting movements. It uses a 20 m/s mainline cap and 5 m/s on diverging connectors/storage tracks, extending slow regions until the entire train clears. Terminal preparation is 120 seconds; an additional yard reversal is 60 seconds. Yard clearance is 10 m, buffer clearance 5 m, and mainline clearance 25 m. These are not verified MTA settings.

Count each preparation once. The same-terminal fleet allowance and the departure-path pause describe the same 120 seconds before departure. Yard arrival followed by passenger departure needs the final terminal preparation recorded in that departure path. Changed sensitivity settings require regenerating geometry-clearance and fleet checks.

**The conservative crossover assumption does not fit every published 8 Av interval.** Of 5,876 terminal-variant checks, 1,498 are too tight: arrival into berth 1 or departure from berth 2. The largest clear-track shortfall is **22.69 seconds**. The other variant passes its individual interval check, but selecting different arrival/departure berths independently would be invalid. We do not claim that fixes the complete trip.

Published times remain targets. The simulator must carry delay into subsequent duties and measure whether later slack clears it. We did not raise crossover speed without evidence merely to make the timetable pass. The earlier mainline-only calculation did not include these terminal movements.

## Updated inputs

| File | Purpose |
|---|---|
| `data/l_research_movements.parquet` | Named paths, reversal phases, offsets and speed assumptions |
| `data/l_research_service_paths.parquet` | Five stopping patterns and terminal-section replacements |
| `data/l_movement_rules.json` | Berth selection, conflicts, yard admission, clearances and waiting rules |
| `data/l_research_yard_berths.parquet` | Twenty storage positions and access paths |
| `data/l_november_fleet.csv` | Fixed vehicle identifiers and first/last duties |
| `data/l_november_duties.parquet` | All warm-up and evaluation trips with assigned vehicles |
| `data/l_november_vehicle_links.parquet` | Connections, positioning and time allowances |
| `data/l_initial_vehicle_positions.csv` | Physical starting positions |
| `data/l_initial_positioning.parquet` | Paths from initial positions to first duties |
| `configs/l_fleet_plan.json` | Setup, warm-up, scoring, delayed reuse and final-storage requirements |
| `data/l_terminal_interval_audit.csv` | Timing checks, including failures |
| `data/l_completion.json` | Completion checks and remaining Stage 2 tests |

These research paths supplement the older source-review tables. Raw geometric candidates stay unapproved; only the enumerated paths carry explicit research permission assumptions.

## Completion checks

- [x] Terminal arrivals/departures meet at the same physical berth.
- [x] Myrtle reversal and East 105 positioning have continuous prescribed paths.
- [x] All five patterns and all requested trips retained.
- [x] Fixed fleet assigned; nominal vehicle duties and transition allowances do not overlap.
- [x] All 25 initial vehicles have fitting, non-overlapping positions.
- [x] Source geometry and assumed operating permissions/settings distinguished.
- [ ] Execute setup, warm-up and joint mainline/terminal/yard movements without conflicts.
- [ ] Measure complete-timetable delays, queues and fleet adequacy in Stage 2.
- [ ] Verify delayed reuse, final storage and train conservation over continuous runs.

The requested L operating inputs are now defined and testable. Full project Stage 1 remains open for expanded services. `simulation_ready` stays false because a simulator has not yet demonstrated these behaviors.
