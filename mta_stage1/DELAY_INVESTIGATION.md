**Latest dispatch results:** [Setup positioning and Myrtle waiting fixed](NOMINAL_DISPATCH.md). Both runs complete 554 trips; all final arrivals are within five minutes, with mean lateness of 20.76/14.75 seconds at 10/15 mph. Literal zero delay is not achieved. 90 tests pass. Earlier results below are historical.

**Latest update — rolling protection:** [Following by spacing and stopping distance](ROLLING_PROTECTION.md). Both profiles complete 554 trips with 25 trains; mean delay is 3.17 minutes at 10 mph and 2.71 at 15 mph. 87 tests pass, including unexpected stops. Earlier whole-section findings below are historical.

# L-only delay investigation — 22 November 2026

The first physical baseline had avoidable terminal restrictions, an empty-positioning timing error, and a fleet assignment that crowded Canarsie platforms. Correcting those improves service, but does not eliminate delay.

## Before and after

Same scheduled trips, speed limits, 120-second terminal preparation, 150 m trains and 25-vehicle fleet. The revised vehicle-to-trip assignment is fixed before simulation. No trains are added or reassigned during the run.

| Measure | Original 10 mph | Corrected 10 mph | Original 15 mph | Corrected 15 mph |
|---|---:|---:|---:|---:|
| Completed trips | 554/554 | 554/554 | 554/554 | 554/554 |
| Arrival within five minutes | 286 (51.6%) | 416 (75.1%) | 305 (55.1%) | 421 (76.0%) |
| Mean arrival delay | 9.95 min | 6.20 min | 8.61 min | 5.65 min |
| Largest arrival delay | 67.36 min | 56.94 min | 65.29 min | 56.33 min |
| Vehicles finishing and stored | 25 | 25 | 25 | 25 |
| Conflicting reservations | 0 | 0 | 0 | 0 |

The mean delay reduction is about 38% at 10 mph and 34% at 15 mph. Results include every requested trip, with two hours after the scoring day to finish existing requests. They are not evidence of actual MTA performance.

## What caused the delays and what changed

### Overly broad terminal locks

The original rule locked both mainline tracks whenever either was used near a terminal. That prevented simultaneous straight movements on physically separate tracks. It also made Canarsie yard connectors lock Q1 even though the saved geometry connects them to Q2 and places them more than four metres from Q1.

Straight movements now lock their own track. Each connector locks the tracks its saved geometry touches or crosses, using the existing 0.25 m geometry tolerance. A crossover between Q1 and Q2 still locks both; the Q2-to-yard connectors lock Q2. The two-track crossover regression tests reject conflicting movements in both directions.

This is a geometry-supported research assumption, not confirmation of NYCT interlocking permissions. The exact groups used by each run are saved in its protection_rules.json.

Allowing separate straight movements alone barely changed mean delay (597.14 to 595.80 seconds at 10 mph). Scoping connector locks brought it to 575.08 seconds. These changes were justified by the conflict tests, not selected solely for a better average.

### Empty trains positioned two minutes too early

The planned start time subtracted 120 seconds of preparation even though the engine completed that preparation during the preceding wait. Trains therefore reached East 105 or a terminal berth 120 seconds earlier than intended and occupied it while waiting.

The start-time calculation now subtracts only movement time, later reversal pauses, the required preparation after arrival and the existing 30-second allowance. The initial preparation still must be completed before departure. Tests cover both a direct positioning move and a yard move with an intermediate reversal. With the original fleet assignment, mean delay became 557.10 seconds at 10 mph. The corresponding 15 mph run was worse than its original result, illustrating that changed contention can change the departure order; speed alone does not guarantee improvement.

### Fixed fleet assignment crowded terminal platforms

The old offline assignment preferred the longest-waiting eligible train. That repeatedly sent long-idle vehicles out of storage while recently arrived trains waited in terminal platforms. Under the existing rule that retains layovers of up to 1,000 seconds in a platform, nominal Canarsie demand reached five simultaneous berths. Even an optimistic calculation, omitting switch and shunt time, exceeded the available two berths for 10,140 seconds of the scoring day.

The assignment now prefers the most recently arrived eligible train at the correct origin. Longer-idle trains can remain stored. Minimum transitions and fixed routes remain unchanged. Nominal Canarsie demand in that same check is now at most two berths; this check alone is not a proof of physical feasibility.

The rebuilt 28-day duties still use 25 trains and retain all 14,748 evaluation requests plus 446 Sunday requests. Every requested-trip field except assigned vehicle ID is unchanged. Initial duties, initial positions, empty-positioning paths, and both speed-profile movement tables are unchanged. The physical reruns, rather than the berth calculation, establish the completion results above.

### End-of-day storage handled actual arrival order incorrectly

The revised fleet exposed cases the first assignment had not exercised:
- A vehicle finishing at Myrtle must move physically to Canarsie before entering its yard. It now executes that empty trip.
- Two nominally last 8 Av arrivals could park permanently before an earlier scheduled but delayed train arrived. Storage now uses actual completed arrivals and leaves room for outstanding trips.
- A final parking request could wait forever if the yard filled while it waited. It may now remain in its existing terminal berth when every yard destination is occupied by a vehicle whose duties and storage are complete. Ordinary parking requests continue to wait for available space.

An attempted advance claim on a single yard slot was rejected: it stranded setup trains when no slot was free yet. The retained solution preserves all available parking paths and checks the final-storage fallback at dispatch time.

## Validation

- 68 tests pass, including regressions for parallel tracks, conflicting crossovers, geometry-scoped yard connections, preparation timing, recent-arrival fleet selection, final Myrtle movement, late 8 Av arrivals and a full yard.
- Both full runs complete all 554 requested trips, retain all 25 vehicles, finish their storage programs and have no pending requests.
- Continuous reservation histories have no conflicting ownership. Independent body-position checks at five-second intervals and motion boundaries found no uncovered samples or invalid motion bounds: 396,256 samples at 10 mph and 396,249 at 15 mph.
- Existing fine-sampling fixtures check 1, 0.5 and 0.25 second intervals. These sample analytical trajectories; they are not numerical integration comparisons.
- The corrected 10 mph run repeats with identical output hashes; both current run manifests match their saved inputs and code.
- The revised input builder reproduces the saved data/config files without differences.
- Original sources and requested timetable remain unchanged. Before-change results and code are retained in delay_investigation/before; the original assignment and the protection/timing-only comparison are in before_fleet_revision.

## Remaining restriction and next work

The simulator still requires the complete movement to the next stopping point to be free before departure. This is more restrictive than allowing a following train to advance and brake behind the train ahead. It is particularly relevant on the long river crossing. This investigation did not implement moving-block protection or prove how much delay that remaining restriction causes.

Waiting remains concentrated near Canarsie, with the river crossing also prominent. A rigorous next comparison needs a rolling mainline movement limit based on train separation and stopping distance, including tests where the train ahead stops unexpectedly. Simply removing the current reservations would invalidate collision protection.

Do not mark the timetable punctual, the full Stage 2 complete, or the system ready for RL comparisons. The remaining tail of delays is substantial. The seven-day and 28-day physical runs, actual NYCT terminal permissions and passenger transfers remain unvalidated.

## Files and reproduction

- [Current baseline details](PHYSICAL_BASELINE.md)
- [Before/after numbers](delay_investigation/comparison.json)
- [Nominal terminal capacity check](delay_investigation/nominal_terminal_capacity.json)
- [Largest-wait position snapshots](delay_investigation/largest_wait_positions.json)

From the workspace root:

```sh
rtk proxy outputs/mta_stage1/.venv/bin/python -m pytest outputs/mta_stage1/tests -q
rtk proxy outputs/mta_stage1/.venv/bin/python outputs/mta_stage1/scripts/check_terminal_capacity.py
rtk proxy outputs/mta_stage1/.venv/bin/python outputs/mta_stage1/scripts/run_physical_baseline.py --profile base_10mph
rtk proxy outputs/mta_stage1/.venv/bin/python outputs/mta_stage1/scripts/run_physical_baseline.py --profile comparison_15mph
```
