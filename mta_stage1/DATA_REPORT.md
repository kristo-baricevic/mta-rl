**Latest movement/fleet update:** [L turnbacks, positioning and finite fleet](L_MOVEMENTS_AND_FLEET.md). This supplies the previously missing L operating definitions and records the remaining execution checks.

**Latest L-only review:** [Operating inputs and completion checks](L_OPERATING_REVIEW.md). This supersedes the earlier L-only assumption and candidate-link status below; original source findings remain unchanged.

> **Updated source search:** see [New data and source checks](SOURCE_RESEARCH.md). The historical platform lengths, October passenger estimates and August operating schedules below are now included; current operating approval and measured transfer walks remain open.

# Stage 1 findings

The saved data is enough to establish the study's stations, schedules, passenger connections, and physical track geometry. It is **not yet enough to run trains correctly**. The remaining work is to select and check train paths, stopping positions and operating assumptions.

## What we checked and prepared

| Item | Result |
|---|---|
| Original archive | All 289 files passed the size/hash check; no changes or additions |
| L stops | All 24 present in both scheduled directions |
| Study services | L plus all 18 requested connections; express F and 6 variants retained under F and 6 |
| Schedule | 15,183 trip definitions, 484,615 stop-time rows, 224 distinct scheduled route/stop patterns |
| Four-week development schedule | 159,141 dated trips, 16 November–13 December 2026; holiday exceptions applied |
| Passenger connections directly involving L | 10 station-to-station links, recorded in both directions (20 rows) |
| Full-system physical geometry | 1,857 track records, 1,923 component assignments, 7,672 calibration points |
| L/Canarsie extract | 18 Canarsie track records plus 24 yard candidates; 43 separate geometric pieces |
| Station-to-main-track checks | 48 candidates; every station centre is within 7.21 m of each main track |
| Route order | All five L schedule patterns follow the station order along both candidate main tracks; this does not select the permitted track for either direction |

The regular feed was retrieved on 9 November 2026 and identifies its version as `20261028-fall-2026-pick-with-long-term-supplements`. Its stated date coverage is 1 November 2026–15 May 2027. We used that preserved version, rather than silently replacing it with a current download. All dates inspected here are development data, not untouched final tests.

The separate supplemented ZIP contains 77,680 trip definitions versus 20,310 in the full regular ZIP. Although their feed-version labels match, their trip tables do not. We kept them separate and used the regular feed consistently. The study's 15,183 definitions are the selected 19 services, not the whole subway.

## Details that change the implementation

**Not every L trip runs end to end.** The saved timetable has five L stop patterns: both full-length directions, an East 105 St start, and both directions between 8 Av and Myrtle–Wyckoff. These are retained. They require explicit starting/reversing arrangements; removing them would change the timetable.

**Transfers depend on service patterns.** The map includes every service appearing at the linked station in the saved feed, not a promise of simultaneous or all-day service. This matters particularly at Junius St: the saved patterns include 2, 3, 4 and 5 there. W and Z are weekday-only in this feed. Availability must be checked against the actual onward trip and date, not just the map label.

**The saved walking links are useful, but their times are not measurements.** GTFS gives 90 seconds between L/8 Av and A/C/E, 180 seconds for most other direct L connections, and 300 seconds for Livonia–Junius. These are minimum transfer times used in journey planning. The package proposes low/base/high walk settings of 1, 1.5 and 2 times those values, clearly marked as assumptions. We must not add the source minimum a second time after simulating a walk.

**Arrival and departure times often match.** 455,586 of the 484,615 selected stop-time rows have identical arrival/departure times. That does not mean trains board passengers instantly. The simulator needs a separate, explicit minimum stop and boarding-time model.

**Disconnected tracks remain disconnected.** `BMT-Q-3/4` has two pieces totaling about 742.17 m, rather than a continuous track spanning its stationing-number range. Lengths come from geometry converted from US survey feet, not by subtracting stationing labels.

**The broader boundary check found 17 contacts to review outside the earlier L/yard extract.** The complete check contains 263 directed endpoint/contact candidates within 10 m. Nearby BMT-J, BMT-DO and other track records appear among them. Some close contacts can be tracks at different levels. Even a zero-distance contact is not an approved movement. Both directions of endpoint-to-track contact are checked; crossings between two interiors are not automatically made into junctions.

**The new native export retains measured coordinates.** This reader emitted a warning about unsupported measured geometry, but the Arrow WKB actually retained M coordinates and the stored parts pass a `has_m` check. We preserve native WKB, calibration records and the original geodatabase. The map GeoJSON is deliberately 2D. This does not claim full ArcGIS linear-referencing behavior or reinterpret the measurements as cumulative geometric distances.

## What is missing, and what we do about it

| Missing or unapproved information | Treatment and next step |
|---|---|
| Permitted track direction, switches, terminal reversal and conflicting movements | **Blocks train simulation.** Review and record explicit paths for full-length and shorter L trips. Candidate contacts remain disabled. |
| Current track-side stopping positions and platform lengths | **Blocks train simulation.** Historical official lengths for all 24 L stations are now included. Use the saved 48 candidates to review placement; station centres alone cannot distinguish the two tracks. |
| Speeds, train dimensions/capacity, acceleration/braking, boarding rates, stop time and terminal preparation | **Blocks train simulation.** Complete each applicable class/section/station entry with evidence or a labeled assumption and a sensitivity range. No invented default fills the missing entries. |
| Vehicle assignments | August schedules now supply planned next-trip times; 3,757 unique candidate links found. Midnight dates, unmatched trips, fleet continuity and applicability to November remain unresolved. No physical car serial assignments found. |
| Physical paths for the expanded services | **Blocks the expanded simulation.** All 224 schedule patterns are present, but their shared track resources and boundaries are not yet reviewed. Do not use passenger shapes as train tracks. |
| Measured walks and station pathways (`pathways.txt` absent) | Use explicitly synthetic low/base/high walks initially; do not describe them as measured MTA values. Walking and boarding still require Stage 2 tests. |
| Passenger origin/destination and transfer demand | Official October estimates now included for pairs touching L complexes. Route choice and transfer counts remain modeled; full expanded-system demand still needs extraction. See SOURCE_RESEARCH.md. |
| Physical repair durations and detailed failure locations | Later disruption work. Existing incident/reliability/alert files are samples or aggregates; an alert's duration is not a repair duration. Not needed to finish the schedule/geometry audit. |

The archived General Orders, historical schedule samples, incident/reliability samples, alert examples and live snapshots remain available as research evidence. This build does not pretend they form a complete operational history. It does not decode the saved live L protobuf or use a single snapshot as continuous train-position data.

## Checks and limits

The tests cover after-midnight schedule times, holiday changes, daylight-saving conversion, unique dated trip IDs, physical length units, separate multipart geometry, express variants, passenger/track separation, missing operating values, external endpoint contacts, full L coverage, and stop order along main-track candidates. Every included scheduled stop was checked for a valid reference and chronological arrival/departure order.

Time conversion follows the [GTFS reference](https://gtfs.org/documentation/schedule/reference/): elapsed time from local noon minus twelve hours, with the service date preserved. This avoids silently treating every clock-change day as an ordinary midnight-based day.

The map PNGs were visually inspected. The L map separates the stop/transfer schematic from the physical geometry. The expanded map shows complete passenger-service shapes. The terminal views show surrounding physical tracks for follow-up review.

**Next concrete task:** review L track assignments and prescribed terminal/short-trip movements, then fill the L-specific operating parameters. The package deliberately rejects simulation-ready status until that work is done. The broader Stage 1 completion box remains unchecked.
