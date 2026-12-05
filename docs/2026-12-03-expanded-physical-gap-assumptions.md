# Approved rules for missing expanded physical inputs

Status: approved by the user on December 3, 2026. Apply only after rechecking
the saved measurements and retain usable measured values. This fills gaps in the existing 19-service model;
it adds no passenger services, changes no published trip, and does not alter the
frozen L baseline. The user approved this proposal and requested a recheck of
measurements already acquired.

The reviewed data currently supplies 1,316 usable platform/vehicle records.
Another 261 mapped records lack a matching length, 13 have conflicting
measurements, and four do not fit the modeled open doors. These are contextual
records, not counts of distinct stations. The 144 historical empty-movement
templates for the connecting services name endpoints but no physical tracks.
Nine November stopping patterns have no exact August counterpart; those patterns
account for 1,054 connecting trips in the seven-day timetable.

## Approved platform assumptions

Keep usable published/historical measurements and the approved partial-platform
operation at 145 St on the 3. Where measurements are absent or clearly unusable
for the modeled current service, use a labeled nominal platform length:

| Division | Base | Low comparison | High comparison |
|---|---:|---:|---:|
| IRT: services 1–6 | 160 m | 155 m | 170 m |
| BMT/IND: lettered services | 185 m | 180 m | 200 m |

These are research assumptions, not claimed measurements. For conflicting
lengths that all fit the modeled doors, use the shortest reported value and
retain the others as comparison values. If any reported value does not fit,
retain the discrepancy explicitly and use the nominal fallback only under this
approval. Keep the existing door-span rule, full-body protection, and approximate
center-position rule. A proposed platform that still cannot fit its physical
track is an unresolved geometry problem, not permission to extend track.

## Approved operating-path assumptions

Use complete observed track sequences wherever available. For the missing
patterns, combine observed same-corridor sections only when the resulting path
visits every November stop in order and is continuous in the source GIS.
Select one prescribed route before the simulation; RL does not choose routes.

For terminal and storage movements whose source track fields are blank, derive
explicit candidate paths from the source track geometry between the documented
endpoints. Use the shortest continuous compatible path, with no interior-crossing
connections, no mismatched source levels and no passenger-transfer connections.
Permit a direction reversal only at an explicitly recorded terminal/relay/storage
location, with enough room for the full train to clear the conflicting tracks.
Save the actual segments and conflict areas; do not model a reversal or yard move
as an instantaneous relocation. Treat the selected path as a research operating
assumption, not as a verified MTA operating instruction.

Use the already approved **10 mph switch speed, 120-second terminal preparation,
vehicle sizes, acceleration/braking and protection margin**. Keep the existing
comparison values. Do not refit these values merely to improve on-time results.

## Approved fleet assumptions

Define finite, non-overlapping parking positions on actual connected storage
tracks, with explicit entry and exit paths. Count capacity from the modeled
usable track lengths and compare it with the saved yard-capacity evidence;
capacity totals alone do not create parking slots. Do not use an active
passenger platform as unlimited storage.

Assign the earliest available compatible train under the plan's existing rule,
using the declared movement travel/preparation times. Choose the modeled fleet
before the run, keep it fixed, and report its size by vehicle class and initial
location. No replacement trains appear during simulation. A delayed train or
storage move delays its next assigned trip. Reject missing paths, overlapping
initial positions or insufficient parking instead of silently inventing space.

Approval permits implementing these rules and testing their physical
execution. It does not certify the expanded inputs or complete the setup by
itself; track protection, terminal queues, fleet reuse and the expanded baseline
still have to pass their checks.
