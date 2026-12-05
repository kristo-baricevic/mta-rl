# Two approved input corrections

The user approved both corrections on December 3, 2026. They do not change the frozen L run.

## Different platforms cannot share a zero walking time

The saved GTFS transfer table has 49 records with a zero minimum. Most are
station-to-itself records. The new converter incorrectly expanded these to zero
walking time between opposite-direction platforms. A GTFS minimum is not a
measured walk. The paused first-day route build is not an accepted input.

Approved correction: keep zero time only for an actual same-platform change.
For distinct platforms where the source minimum is zero, use the same ordinary
transfer assumption already used elsewhere: **180 / 270 / 360 seconds** for the
low/base/high walking cases. Record the source zero and the assumed replacement
separately. Preserve all positive source minima and their existing multipliers.
Rebuild the timetable walking links and every affected fixed passenger route.

## Fit the open doors, while protecting the whole train

The approved draft required the whole train to fit beside the platform. That is
too strict as a general rule. Twenty currently matched service/platform records
are 0.4–4.3 m shorter than the nominal whole train. Also, MTA documents explicitly
say only the first five cars open at 145 St on the 3:
https://www.mta.info/document/130881 (map on page 1).

Approved research approximation: the first and last usable doors are **2.5 m
from the corresponding ends of the train**, with 2.0/2.5/3.0 m sensitivity values.
Require the usable door span to fit the platform. Keep the full train length
for track occupancy, braking clearance, junction clearance, and storage.

At the 3's 145 St station only, use the front five cars for boarding/alighting,
consistent with the MTA restriction. Position that half of the train at the
platform and use half the approved ten-car boarding/alighting rates. Capacity
still belongs to the whole train; this model does not track walking between cars.
Do not shorten trains or stretch historical platforms to pass the check.

The 2.5 m end-door allowance and rate scaling are research assumptions, not
measurements from car drawings. Conflicting, missing, or substantially shorter
platform records still require review; this is not a blanket clearance override.

**Status: both corrections approved by the user on December 3, 2026.**

Implemented in `expanded_operating_assumptions.json`, `expanded_schedule.py`,
`expanded_platforms.py`, and the per-stop passenger-rate handling. The original
zero-walk route build is marked invalid. Its replacement uses
`runs/expanded_setup_20261203/corrected_walking_schedule/` and preserves the
same generated passenger arrivals.
