# L–G timetable transfer demonstration

Goal: run the existing physical L simulator with G timetable service and live
passenger transfers at Lorimer St–Metropolitan Av. No RL or frozen-input changes.

## Design and explicit assumptions

- Use the existing November 16 timetable and calendars. Run G trips already underway at midnight and all G trips starting
  in the first two hours, including all 21 stops and both directions. Keep the
  L's existing setup, finite fleet, timetable controller, and finish period.
- Project G stops onto the supplied GTFS route shape in metres (UTM 18N). Each
  direction shares one simplified track. There is no train path between L and G.
  This is a corridor demonstration, not a reviewed G switch/terminal layout.
- G uses the existing acceleration/braking model, an assumed 20 m/s speed cap,
  10-second minimum station stop, and the engine's conservative 150 m protection
  envelope. Terminal entry/storage use abstract extensions beyond each directional corridor; no extra switching paths are invented. Assign
  one pre-existing vehicle per demonstration trip; no spawning or deletion.
  Actual G vehicle workings, terminal turnbacks/reuse, and shared F service are
  outside this demonstration and must be reviewed before full-network claims.
- Walking tests use the input's 180/270/360 seconds; only the GTFS transfer minimum
  is sourced. Walking durations, passenger counts, available places, and boarding
  rates are assumptions. Stress cases intentionally limit capacity/boarding speed.
- Reuse the live passenger bridge with one common physical engine and clock.
  Boarding may delay trains; passenger transfers never grant track access.

## Tasks and completion checks

- [x] Fail then pass tests for G input extraction, fixed directional tracks,
  real timetable movements, finite vehicles, and no early departures.
- [x] Connect L and G through the existing passenger bridge; test both transfer
  directions, walking thresholds, boarding duration, full trains/group splitting,
  late inbound service, cutoff accounting, and shared-track safety.
- [x] Run the actual two-hour L–G scenarios and export schedules, assumptions,
  train/passenger event traces, checks, and a readable report/visual.
- [x] Run the full suite and a fresh exact frozen-baseline comparison. Self-review
  under the user's single-agent instruction. No commit or push requested.

## Completion evidence

308 tests passed; all eight end-to-end scenarios passed. Source-calendar review
found and corrected omitted previous-service-day G trips after midnight. A
regression test pins the Sunday 24:04 northbound trip and pre-midnight carry-in.
The final two-hour window contains 17 scored L departures and 17 overlapping G
trips; all complete. All 14 passengers finish in every passenger case. Full G
trains leave eight people waiting; later trains take three then five. Slow
boarding delays the physical G departure by 47 seconds. A new 24-hour L-only
run exactly matches every compared frozen record; all 1,193 archive files verify.
See `runs/lg_transfer/REPORT.md` for results and assumptions.

Self-review: the midnight source-calendar issue was fixed and tested before the
final cases. G trains use no invented crossovers; abstract extensions along the
two directional corridors provide staging. This is not a validated terminal
layout or finite-fleet reuse plan for G. Full shared-track F operations remain
outside the demonstration. No frozen simulator code or input was changed.
