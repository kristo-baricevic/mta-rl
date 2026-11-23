**Latest movement/fleet update:** [L turnbacks, positioning and finite fleet](L_MOVEMENTS_AND_FLEET.md). This supplies the previously missing L operating definitions and records the remaining execution checks.

# L-only operating-input review

**Result:** normal mainline directions, approximate platform positions, operating assumptions and same-train link checks are now recorded. The complete L timetable is **not yet ready to simulate**: terminal/short-trip movements and a continuous November fleet still need work.

This review uses the saved sources. No original source record or archived research file was changed. Run `scripts/review_l_operations.py` to rebuild it, or `scripts/build_inputs.py` to rebuild all inputs.

## Resolved from the available data

| Item | Finding | Output |
|---|---|---|
| Normal direction | Manhattan-bound uses Q2 and Canarsie-bound uses Q1 in the ordinary schedule records. South of Broadway Junction, the schedule calls these tracks P2/P1; the GIS continues to call them BMT-Q-2/1. This is a location-specific interpretation, not a global renaming rule. | `l_review_track_crosswalk.csv` |
| All five L stopping patterns | Both full-length directions, both Myrtle–Wyckoff shorter trips, and the East 105 St start all map to ordered mainline sections. No shorter trip was dropped. | `l_review_paths.parquet` |
| Mainline distances | 46 directional station-to-station sections, measured along the retained physical geometry. | `l_review_sections.csv` |
| Platform placement | 48 directional platform positions, using the official historical lengths and projected station centres as explicit approximations. | `l_review_platforms.csv` |
| Track contacts | 33 endpoint contacts between named crossover/storage pieces and specific main/storage tracks, within 0.25 m in the GIS. None becomes permission to move merely because it touches another line. | `l_review_connector_contacts.csv` |
| Planned train reuse | 3,806 links match without changing their published next-trip date; another 100 match uniquely after an explicit one-day adjustment. Original timestamps remain available alongside reviewed values. | `l_review_next_trip_links.csv` |

The direction rule is for normal service. August contains opposite-track exceptions around 3 Av–Bedford and Broadway Junction, plus passenger-stop records on J tracks. These have not been turned into discretionary route choices or silently attached to November trips.

The historical platform lengths are long enough for the proposed 150 m development train and its 145–155 m sensitivity range. Three projected platform centres needed a small shift to keep the assumed platform inside the stored track geometry: about 1.7 m on each 8 Av track and 4.36 m on Canarsie's northbound track. These are modeling adjustments, not newly discovered surveys. The 14 historical/secondary length disagreements and DeKalb record issue remain flagged.

## Explicit development assumptions

These are starting values for building and testing the simulator, **not measured MTA settings or manufacturer specifications**. They apply only to L. The full ledger, including units and reasons, is `configs/l_operating_assumptions.json`.

| Setting | Starting value | Values to test |
|---|---:|---:|
| Train length | 150 m | 145–155 m |
| Cars per train | 8 | Fixed at 8 |
| Passenger capacity | 1,200 | 1,000–1,600 |
| Acceleration | 1.0 m/s² | 0.8–1.2 |
| Braking | 1.1 m/s² | 0.8–1.3 |
| Mainline speed cap | 20 m/s, about 45 mph | 15–24 m/s |
| Extra clearance | 25 m | 15–50 m |
| Minimum station stop | 10 seconds | 5, 10, 15 and 20 seconds |
| Boarding rate, whole train | 12 people/second | 8–20 |
| Alighting rate, whole train | 16 people/second | 10–24 |
| Terminal preparation | 120 seconds | 60–240 |

Boarding/alighting can extend a station stop beyond its minimum. The rates are for the whole train; they must not be multiplied by the number of cars or doors again. Terminal preparation does not include any additional travel needed to reverse or change platform tracks. A speed cap is a research assumption, not a claim about a posted speed limit.

### Why the starting minimum stop is 10 seconds

We checked all **34,207 adjacent-stop intervals across 1,498 L trip templates**. The calculation assumes a clear, level track; starts and finishes each section at rest; includes acceleration/braking; and adds the minimum stop at intermediate stations. It ignores passenger load, other trains and terminal movements.

| Minimum stop | Intervals too short under those assumptions | Largest shortfall |
|---|---:|---:|
| 5 seconds | 0 | 0 |
| 10 seconds | 0 | 0 |
| 15 seconds | 1,151 | 0.57 seconds |
| 20 seconds | 4,732 | 5.57 seconds |

A 10-second floor is therefore a workable **development choice**, while 20 seconds remains a sensitivity case. This does not establish that real trains stop for ten seconds. Nor does it establish that the full timetable works: boarding, queues, reversals and terminal capacity may add delay. The source timetable was not changed to make the check pass. These are development checks, not final experimental results.

## Train-reuse review

The source dictionary explains that a train ID contains its starting clock time, including a `+` for thirty seconds. That allows **52 missing start times** to be decoded and explicitly labeled as coming from the train ID. It does not reveal a missing end time.

The date-adjustment rule is deliberately narrow: only examine a one- or two-day increment when the published next-trip timestamp precedes the trip's end, and retain it only if there is one matching next trip of the right type, at the right station, within an hour. All 100 successful corrections used one day. No original field was overwritten. We checked that accepted links have no competing predecessor or cycle.

| Link result | Trips |
|---|---:|
| Matching published date | 3,806 |
| Matching inferred one-day correction | 100 |
| Date problem still unmatched | 7 |
| Other unmatched next-trip references | 66 |
| Missing end time | 48 |
| No next-trip time supplied | 291 |

Six of the seven remaining date problems occur at the latest downloaded service date, August 22; a following-day record may be needed. We did not invent it. The 48 missing end times include all 45 Myrtle relay trips and three trips coming into service. Of the 291 trips without a next-trip time, 183 are trips into storage; those may legitimately end a chain. The other 108 passenger trips still require investigation.

The accepted links form **412 chain fragments**, covering every downloaded trip once. **That is not a requirement for 412 physical trains.** Several fragments may belong to one train across storage or missing records. The raw schedule, reviewed trip table and link table remain separate.

August chains help us understand the assignment rules. They are not November fleet assignments. The next fleet build must assign a finite set of vehicles to November's own trips, account for terminal preparation and storage, and preserve those assignments when trains run late.

## Still unresolved

1. **Terminal movements at 8 Av and Canarsie.** The GIS contains named crossovers and the historical drawings show terminal arrangements. The next task is to trace an explicit arrival/reversal/departure path with platform occupancy and switch conflicts. A train must not jump from the arrival track to the normal departure track. Relevant GIS pieces include Q11/Q13 at 8 Av and Q841/Q843 near Canarsie.
2. **Myrtle–Wyckoff turnbacks.** The 45 relay records confirm that a repositioning operation is scheduled there, but contain no track or event-time fields. The Q3/4 storage geometry and Q317 connector are candidates to trace; their pieces remain separate and disabled until the path is reviewed.
3. **East 105 St starting trips.** A train must arrive or be positioned there before its scheduled first passenger departure. No new train may appear simply because a trip starts there.
4. **The continuous November fleet.** Resolve storage and date boundaries, then build assignments against the November timetable. Actual vehicle serial numbers are not required for a research fleet, but finite vehicles and physically possible reuse are required.

Current switch permissions, platform endpoints and actual operating values are not established by this review. The simulator can use declared approximations where justified, but its movement paths must be explicit and geometrically supported.

## Completion checks

- [x] Normal L mainline directions reviewed against scheduled tracks.
- [x] All 24 stations, both directions and all five stopping patterns retained.
- [x] Platform positions and historical-length assumptions recorded; proposed train lengths fit.
- [x] L-specific operating values, units, reasons and sensitivity ranges supplied.
- [x] Original schedule timestamps preserved; inferred corrections identifiable.
- [x] Linked trips have unique predecessors and no cycles; fragments cover all downloaded trips once.
- [x] Starting assumptions pass the optimistic station-interval calculation.
- [ ] Complete terminal, Myrtle and East 105 movement paths reviewed.
- [ ] Finite November fleet, storage and initial positions assigned.
- [ ] Stage 2: motion, braking, resource occupancy, terminal capacity and passenger boarding tested in the simulator.
- [ ] Stage 2: full timetable run and actual completion/delay results measured.

`data/l_operating_review.json` records these checks separately from full Stage 1 completion. `data/validation.json` still reports `simulation_ready: false`. The full expanded-system work is unchanged.
