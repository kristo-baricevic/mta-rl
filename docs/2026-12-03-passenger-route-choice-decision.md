# Passenger route choice — approved

The implementation plan requires fixed passenger itineraries. The saved MTA
origin/destination estimates identify station complexes, not the services or
platforms each passenger used. Route assignment is approved. The subsequent
[demand-scope correction](2026-12-03-passenger-demand-scope.md) selects which
passengers enter the experiment; source records remain unchanged.

## Approved rule

For each passenger group's fixed arrival time and destination complex:

1. Find feasible scheduled journeys within L, A, C, E, F, M, G, J, Z, N, Q,
   R, W, and 1–6. Multiple transfers are allowed. The user explicitly approved
   this extension on December 3, 2026; a journey need not use L.
2. Apply the declared platform walking time once for each connection.
   Use published schedules, not future simulated delays or capacity outcomes.
3. Choose the journey with the earliest scheduled destination arrival. Break
   ties by fewer transfers, then the ordered service and trip identifiers.
4. Save the chosen platforms, intended trips, original arrival, and passenger
   count before comparing controllers. A later miss or a full train cannot
   change which connection was originally intended.
5. Apply the [nominal two-hour selection rule](2026-12-03-passenger-demand-scope.md)
   before expanded experiments. Preserve unsupported or overly long journeys in
   a separate exclusion report. Invalid input or a routing failure still blocks
   validation. Keep the selected population fixed across compared controllers.

This is a research assumption, not a claim about actual passenger preferences.
It may concentrate demand on a single route where real passengers split across
alternatives. A calibrated probabilistic choice model would be a different
research decision and would need additional parameters/evidence.

**Status: approved by the user on December 3, 2026; implemented.**
`mta_stage1/scripts/passenger_routes.py` selects routes using scheduled times
and explicit directed walking links. `prepare_config` produces a passenger
configuration with fixed journeys and a route-assignment report; save that
configuration once and pass it to every compared run. The passenger factory
copies it and refuses unresolved assignments. It never chooses a new intended
route using live delays or available seats.

The standalone command is `rtk proxy <python> mta_stage1/scripts/passenger_routes.py
--input <schedule-and-demand.json> --output <assigned-routes.json>`.
Its input contains `trips` (IDs, services, ordered platform calls with absolute
arrival/departure seconds), `platform_complexes`, directed `walking_links`
with `walking_s`, and `demand` (group ID, count, arrival, origin/destination
complexes). Output preserves unresolved groups and exits nonzero if any remain.

This implements the route-selection assumption. It does not approve missing
expanded-service track paths, vehicle settings, or platform mappings.

## Verification

The multiple-transfer extension passes tests for three successive train legs,
walking at each change, a full final connecting train, a missed intended trip,
later boarding, passenger-time accounting, and restoration during boarding.
The public transfer observations also include connections after the first one.
The dated 19-service schedule and an actual 242 St–Greenpoint Av route check are
saved in `runs/expanded_setup_20261203/corrected_walking_schedule/`. This schedule
contains 6,614 overlapping trips for November 16 through 02:00 November 17,
including prior-service-day carry-in. It is a routing input, not a physical
expanded-baseline result.

The earlier `multitransfer_schedule/` build is invalid: it allowed zero walking
between distinct platforms when the source GTFS minimum was zero. The replacement
uses the user's approved 180/270/360-second walking assumption in those cases.
The same-platform walk remains zero.

### Earlier one-transfer verification

Seven route-selection tests and fifteen existing passenger/integration tests
pass. They check walking time, unavailable connections, direct-versus-transfer
arrival times, stable choices despite input order, ignored live delay/capacity
fields, unresolved demand retention, and unchanged intended trips after running
different train actions. The factory takes its own copy of the prepared routes.

The existing L–G timetable fixture successfully assigns all 101 passengers in
its two groups and binds those journeys to the passenger engine. The saved
configuration and its checksum are in
`runs/plan_correction_20261203/approved_passenger_routes/`. This is a correctness
fixture, not observed passenger demand or a new training result. All 27 saved
24-hour frozen reference files still match their recorded checksums.
