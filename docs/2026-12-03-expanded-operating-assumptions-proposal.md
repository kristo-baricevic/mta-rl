# Expanded-service assumptions for approval

These research settings for the 18 connecting services were approved by the
user on December 3, 2026. The frozen L configuration stays unchanged.
The user reserved decisions about experimental assumptions; this document makes
the missing choices concrete. This approval does not approve unresolved track paths
or declare the full simulator ready.

## Trains

Use simplified train classes rather than inventing actual November car assignments.
Nominal car lengths and per-car load guidelines come from the saved NYC CEQR 2025
transportation manual, Table 16-8. Using those load guidelines as a boarding cap
is an assumption, not a claim that they are physical maximum capacities.

| Services | Assumed cars | Train length | Base boarding cap | Boarding / alighting |
| --- | ---: | ---: | ---: | ---: |
| 1–6 | 10 × 51 ft | 155.448 m | 1,100 people | 15 / 20 people per second |
| A, E, F, N, Q, R, W | 10 × 60 ft | 182.88 m | 1,450 people | 15 / 20 people per second |
| C, J, M, Z | 8 × 60 ft | 146.304 m | 1,160 people | 12 / 16 people per second |
| G | 5 × 60 ft | 91.44 m | 725 people | 7.5 / 10 people per second |

These service-to-class assignments are approved approximations, including C's
eight-car class. They do not assert which real car model runs each trip. The
five-car G consist is supported by the reviewed MTA G-line capacity document
(https://www.mta.info/document/143306).

For sensitivity checks, keep nominal dimensions and car counts fixed for each
class, vary capacity to 80%/100%/120% of the table, boarding to 1/1.5/2.5 people
per second per car, and alighting to 1.25/2/3 people per second per car. The table
already gives whole-train rates: do not multiply them by cars again.

## Motion and stops

| Setting | Low / base / high | Meaning |
| --- | --- | --- |
| Acceleration | 0.8 / 1.0 / 1.2 m/s² | Constant approximation for each declared class |
| Service braking | 0.8 / 1.1 / 1.3 m/s² | Normal braking approximation |
| Mainline speed cap | 15 / 20 / 24 m/s | Research cap where no posted limit is available |
| Switch speed cap | 5 / 10 / 15 mph | Research cap on prescribed switch paths |
| Extra stopping clearance | 15 / 25 / 50 m | Added to train length and stopping distance |
| Minimum station stop | 5 / 10 / 20 seconds | Passenger boarding/alighting may extend this |
| Terminal preparation | 60 / 120 / 240 seconds | Added to physical reversal travel time |

These are explicit per-class development assumptions, not measured limits.
Clear-track checks must identify any conflict with the real timetable before
full baseline execution; do not change the timetable or hide infeasible trips.
Terminal preparation is deliberately a proposed value, not copied silently from
the calibrated L terminal setting. A later calibration change needs a recorded
decision.

For platforms, use matched historical lengths where available, with station
coordinates projected to the reviewed track as approximate platform centers.
Do not invent a platform length when a source match is absent. The user's later
[approved platform correction](2026-12-03-walking-and-platform-corrections.md)
supersedes the whole-train-fit rule: fit the open-door span beside the platform,
while protecting the full train on the track. Use the approved 2.5 m end allowance
and first-five-car operation at 145 St on the 3. Missing
platform geometry, terminal reversal room, and storage capacity remain blockers.

## Passenger arrivals

Use the saved October weekday/hour estimate as the expected number for each
origin/destination pair. Draw a random whole-person count with that average
(a Poisson count), then place those arrivals randomly within that hour. Keep
each person's time and intended itinerary fixed across compared controllers.
Use the already declared demand seed, 20261121, with separate deterministic
streams for each date/hour/origin/destination. Do not round every small source
estimate to zero, cap demand to train capacity, or force a transfer percentage.

This follows the earlier Poisson-arrival proposal while replacing the old
synthetic 50/50 route split with the complete OD estimates. The user approved
this exact demand-generation rule on December 3. Preserve outside-scope
source records separately. The user's later [demand-scope correction](2026-12-03-passenger-demand-scope.md)
selects the experimental population using nominal journeys of at most two
hours and retains exclusions separately. This replaces the earlier requirement
to simulate all generated people. Once selected, passengers remain counted
even when actual service leaves their journeys unfinished.

## Fleet and paths

The existing plan's earliest-available compatible-train assignment remains the
rule. No new train is created during a run. Apply it only after concrete initial
positions, turnbacks, and storage paths have been reviewed. Yard capacity totals
alone do not define usable parking positions. Historical August train links
remain evidence; November GTFS remains the requested timetable.

**Status: approved by the user on December 3, 2026.** Installed separately in
`mta_stage1/configs/expanded_operating_assumptions.json`. Physical track, platform,
and fleet completion checks remain required before full simulation.
