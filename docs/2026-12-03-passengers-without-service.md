# Passengers with no scheduled journey — decision history

**Superseded by the user's later December 3 instruction:** match passenger
demand to the experiment; unsupported journeys may be excluded. The active
rule and the distinction between exclusions and input errors are documented in
[Passenger demand that matches the experiment](2026-12-03-passenger-demand-scope.md).
Original records remain available, and excluded people are not spawned as
permanently waiting passengers. The earlier decisions below are historical.

**User decision, December 3, 2026: keep blocking the input set.** The proposed
resolution below was not approved and is not active. Preserve every unresolved
passenger and keep `ready=false`; do not run this demand set, omit passengers,
add services, or count them as an accepted no-service category.

The approved scope is the same 19 services. Some stations in the source demand
are served by these services only on occasional trips. In the saved November 16
routing window, Bay Pkwy on the West End line (`B21S`, complex 68) is only a trip
destination: no selected train departs from it. At 9 Av (`B12S`, complex 59), the
selected services depart only three times, ending at 10:25:30. The ordinary D
service is outside the approved scope. These facts come from the saved GTFS,
not a simulation or an assumed service cancellation.

The approved route-choice rule currently says that any passenger without a
scheduled journey blocks input validation. That prevents completing this demand
set even when the absence of service is correctly represented. The subsequently
approved operating draft also requires retaining such passengers.

## Rejected proposal (retained as decision history)

- Keep all generated passengers and the same 19 services.
- If both endpoint complexes are known but the complete supplied timetable has
  no feasible journey, save the passenger as `no_scheduled_route` with their
  original arrival time, origin, destination, and count.
- Once they arrive, count them as waiting and unfinished through the evaluation
  cutoff. Include their time and unfinished-passenger penalty in every method's
  results. They do not board a train or earn a transfer reward.
- Missing station mappings, invalid walking links, incomplete route builds,
  failed route checks, and unknown trips continue to block validation.
- Report the no-service count separately so a fixed scope limitation is visible
  alongside delays that train control can affect. Never silently remove people
  or substitute services outside the approved scope.

This changes the earlier validation rule, not the railway scope, demand, reward
weights, or passenger route-choice rule. It requires the user's approval before
activation, and the user chose to retain the blocking rule. No no-service
passenger has been removed from the saved data.

## Completed investigation

See [the saved report](../runs/missing_journeys_20261203/REPORT.md). The independent router and raw-GTFS comparison found no import or reachability error. 9,598 of the original 14,006 unresolved passengers need the later service omitted by the 26-hour file; the prepared seven-day timetable supplies it. The 4,408 West End Bay Pkwy origins still have no onward service. All passengers remain, and the input stays blocked. No change to the user’s decision.
