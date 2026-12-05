# Passenger demand that matches the experiment

On December 3 the user approved matching passenger demand to the services being
studied and clarified that excluding unsupported journeys is allowed. This
supersedes the earlier requirement that every person in the source demand must
enter the experiment. The 19 services themselves are unchanged.

## Selection rule

Use the ordinary published timetable and the declared base walking times to
choose the earliest scheduled arrival, with the existing tie-break rules.
Include a passenger only if that journey takes **at most two hours** from their
arrival at the origin platform to arrival at the destination platform. Include
waiting, walking and riding in those two hours. Multiple transfers remain allowed.

The two-hour value is an explicit development assumption selected for this
correction, not an observed MTA passenger limit or a claim that every longer
journey is unreasonable. It is separate from the study's two-hour finish period.
A short journey crossing midnight is allowed; waiting until the next morning
does not qualify. Selection considers the fastest scheduled journey, so a slower
alternative cannot rescue a journey that already exceeds the limit.

Prepare this population **before** disruptions or controller comparisons. Save
the included IDs and intended trips and use them for every matched comparison,
including walking-time comparisons. Never select passengers using actual
simulation travel times. Included passengers remain counted if a full train,
missed connection, disruption or controller decision makes their journey take
longer than two hours or leaves it unfinished. There is no two-hour passenger
timeout in the simulator.

## Separate exclusions from errors

- No outgoing or incoming selected service: exclude from the experiment and
  retain the original record and reason. West End Bay Pkwy origins fall here.
- No scheduled journey, or earliest journey longer than two hours: exclude and
  retain the original record and reason. Do not count a next-morning route as
  a correction to normal subway demand.
- Unknown stations, corrupt records, impossible saved connections or a missing
  itinerary despite independently reachable service: fix the input; do not
  count these as exclusions.
- A short timetable must not create false exclusions. The nominal reference
  must cover two hours after every supplied passenger arrival. The script
  rejects insufficient coverage. For subsequent days, prepare enough nominal
  timetable lookahead before selection; do not use the experiment ending as
  evidence that a journey is outside the selected services.

Keep original source estimates and generated arrivals unchanged. Save included
journeys in the normal route partitions and excluded records in separate files.
The selection report must account for everyone: included plus excluded equals
the original count. Do not replace excluded passengers with extra passengers on
the retained routes. Experimental completion percentages use the included
population; report source coverage and exclusions separately.

## Implementation and first-day result

`mta_stage1/scripts/select_study_demand.py` audits the original assigned routes,
checks timetable provenance and coverage, independently checks unresolved
routes, then writes a new population. It never reads controller outputs.
Original assignments and generated demand are preserved.

For November 16, the existing 26-hour timetable provides the required two-hour
lookahead for the full day's arrivals; it is sufficient for this bounded
eligibility check. Extending it to seven days is unnecessary for deciding who
has a journey within two hours. It is still insufficient as a seven-day
simulation timetable.

- Source population: **3,480,497**.
- Included: **3,464,162 (99.53%)**.
- Excluded: **16,335 (0.47%)**: the original 14,006 without a route, plus
  2,329 whose saved earliest journey exceeds two hours.

Results and verification are in
[the selection report](../runs/scoped_demand_20261203/REPORT.md).
This resolves the first-day demand coverage blocker. It does not complete the
expanded tracks, finite-fleet assignments, remaining dates or full simulator.

```sh
rtk proxy <python> mta_stage1/scripts/select_study_demand.py \
  --schedule runs/expanded_setup_20261203/corrected_walking_schedule \
  --assigned runs/expanded_setup_20261203/assigned_passengers_corrected/2026-11-16 \
  --output-dir <new-selection-directory>
```

Use only `destinations` listed in the selected `manifest.json` as experimental
passengers. Do not glob every Parquet file: `excluded-*.parquet` are coverage
records, not people to spawn in the experiment.
