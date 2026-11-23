**Latest baseline:** [Train assignments and storage checked](FLEET_REUSE.md). The real timetable and 25-train fleet are retained. No active terminal wait exceeds 30 minutes in either full-day run; all 22 long Canarsie breaks use yard storage. All 554 trips complete, with 546 final arrivals within one minute in each speed profile. Exact on-time arrivals are 381/392 and mean lateness is 10.47/4.78 seconds at 10/15 mph. 115 tests pass. Earlier results below are historical.

# Zero-delay arrivals restored — 22 November 2026

The drop from 384 to 345 was caused by terminal platform assignments, not an unavoidable cost of the Canarsie yard coordination. The retained fix raises the 10 mph zero-delay count to **410**, while preserving the reduced maximum arrival and departure delays. The 15 mph count rises from 355 to **421**.

## Why the count fell

The paired records contain 144 trips that lost zero lateness and 105 that gained it: a net loss of 39. Of the losses, **133 were at 8 Av, each exactly 28.53025 seconds late**.

At the assumed 10 mph crossover speed, one prescribed terminal arrival path takes 88.53025 seconds; the other takes 46.97503 seconds. The published interval allows 60 seconds. The first-free-platform rule did not consider the effect of a train occupying a platform while waiting for its next trip.

The yard changes altered the sequence of platform choices. For example, L002's long stay at 8 Av moved from platform 1 to platform 2, leaving the faster arrival platform occupied from about 19:13 until its 22:14:30 departure. A diagnostic run found this train blocking 44 arrivals. Simply preferring a faster currently free platform could not solve that problem.

Another failure occurred when an arrival and a departure were due together. The incoming train immediately used the other platform instead of allowing the departing train to clear. That changed which platform later trains used, including trains with long waits between trips.

## What changed

- Platform preferences at 8 Av now account for the published arrival and next-departure times. This helps keep the faster platform available for more arriving trains while another train waits between trips.
- An incoming train may wait briefly for its planned platform when the blocking train has a departure due now and can acquire its path, or when a moving train has already scheduled the necessary track releases within 60 seconds.
- It does not wait for a departure that is still scheduled in the future or for a parked train with no departure. Preference-based waiting is capped at 120 seconds before fallback to another safe platform.
- Without a platform preference, available paths are ranked by predicted arrival lateness, retaining the old order when both can meet the time.

The 60/120-second waiting limits are proposed dispatch settings, separate from the unchanged 120-second terminal preparation. Platform preferences never override physical reservations. Timetables, assigned vehicles, fleet size, permitted paths, speed assumptions, spacing and braking are unchanged. The Canarsie coordination remains active.

## Results

Each full-day run retains all 554 requested trips and all 25 physical trains.

| Measure | 10 mph: coordinated → fixed | 15 mph: coordinated → fixed |
|---|---:|---:|
| Final arrivals with zero lateness | 345 → **410** | 355 → **421** |
| Final arrivals within one minute | 545 → **545** | 546 → **546** |
| Mean final-arrival lateness | 12.33 → **9.01 s** | 5.37 → **4.25 s** |
| Worst final-arrival lateness | 157.71 → **157.71 s** | 133.58 → **133.58 s** |
| Worst first-departure lateness | 118.53 → **118.53 s** | 110.50 → **110.50 s** |
| Mean first-departure lateness | 6.89 → **4.63 s** | 4.24 → **3.37 s** |

All 133 original 8 Av zero-delay losses are recovered. The other 11 original losses are not. Some other trips become later: at 10 mph, 161 trips improve and 98 worsen, with a maximum individual increase of 44.60 seconds; at 15 mph, 163 improve and 96 worsen, with a maximum increase of 27.63 seconds. The 10 mph 95th-percentile arrival delay rises from 29.90 to 33.25 seconds. The fix therefore restores exact punctuality overall while preserving the maximum delays and the counts within one minute; it does not improve every individual trip.

Zero lateness is still counted with the same one-millionth-of-a-second numerical tolerance. No timing threshold or trip denominator was changed.

## Verification

- **112 tests pass**, including platform planning around long terminal stays, conflicts requiring more than two platforms, preservation of alternative indices, occupied-platform fallback, waiting for a departure due now, and refusing to wait for a departure not yet due.
- Both full-day profiles complete all trips and finish all vehicle programs and storage, with no pending requests, conflicting reservations, uncovered body samples or motion-bound errors. Stopping-distance checks pass.
- All 35 Canarsie coordinated exits finish with no open claims. Their preparation checks remain in force.
- The base profile is also checked with half-second motion steps. Exact differences and final source hashes are recorded in the verification file below.
- Data and operating-configuration hashes match the saved comparison runs. The runtime changes are in `physical_core.py`, `run_physical_baseline.py` and the new `platform_plan.py`.

The platform plan is a research dispatch policy based on published schedules. It is not an MTA working timetable or proof of real operating feasibility. Longer runs, disruptions, transfers and full Stage 2 remain open.

## Evidence

- [Three-way comparison and acceptance checks](arrival_choice_investigation/comparison.json)
- [Final verification](arrival_choice_investigation/verification.json)
- [Original lost-zero-delay trips](arrival_choice_investigation/lost_zero_delay_trips.json)
- [Cause summary](arrival_choice_investigation/cause_summary.json)
- [Observed blockers](arrival_choice_investigation/slow_path_blockers.json)
- [Design and unsuccessful intermediate approaches](arrival_choice_investigation/DESIGN.md)
- [Platform planner](scripts/platform_plan.py)
- [Arrival-choice regression tests](tests/test_arrival_choice.py)

Run the existing baseline commands for both profiles, then `scripts/report_arrival_choice.py`. That report checks completion, restoration of zero-delay counts, maximum arrival and departure delays, mean arrival delay, and counts within one minute against the archived coordinated baseline. The `--no-terminal-coordination` option disables Canarsie coordination only; it does not disable the new 8 Av plan.
