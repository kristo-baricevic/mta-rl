**Historical comparison:** Canarsie coordination remains active. Its zero-delay regression is addressed by [the subsequent 8 Av platform-planning fix](PUNCTUALITY_RECOVERY.md).

# Canarsie yard and platform coordination

Implemented 22 November 2026. Empty trains can now start their prescribed yard exit while the train occupying their intended platform prepares to depart. The coordinator keeps that platform available for the yard train, while the physical protection system still decides when each movement is safe in the model.

## How it works

1. Check the intended platform. If occupied, its train must have a pending passenger departure soon, using a path that does not need the yard train's path. A train waiting to move into the yard does not qualify.
2. Once the first yard movement can physically start, record a claim on the intended platform. Other arrivals can use another available platform but cannot take the claimed one.
3. Move the empty train to the existing waiting position on the yard access track. The whole train fits there, clear of the terminal junction.
4. Keep the required 60-second intermediate preparation. Enter the platform only when the physical route and stopping position are clear.
5. Release the claim on arrival. Keep the required 120-second terminal preparation before passenger departure.

The coordinator checks actual pending movements and their scheduled times. It does not assume that a predicted departure has happened, bypass occupied track, create trains, change trip assignments or anticipate unknown disruptions. If a departure is delayed, the yard train waits under physical protection.

This is a Canarsie yard-exit and platform-admission rule, not an optimizer for the whole line. The existing prescribed paths, assumed speeds and preparation times remain unchanged.

## Full-day comparison

Both profiles use the same 554 requested passenger trips and 25 physical trains. The Sunday warm-up, scoring day and two-hour finish period are unchanged.

| Measure | 10 mph before → coordinated | 15 mph before → coordinated |
|---|---:|---:|
| Completed trips | 554 → 554 | 554 → 554 |
| Final arrivals within one minute | 535 → 545 | 544 → 546 |
| Final arrivals within five minutes | 554 → 554 | 554 → 554 |
| Largest final-arrival lateness | 277.56 → 157.71 s | 259.48 → 133.58 s |
| Mean final-arrival lateness | 12.65 → 12.33 s | 6.67 → 5.37 s |
| First departures within one minute | 522 → 541 | 528 → 542 |
| First departures within five minutes | 553 → 554 | 553 → 554 |
| Largest first-departure lateness | 324.73 → 118.53 s | 319.96 → 110.50 s |
| Final arrivals with no positive lateness | 384 → 345 | 351 → 355 |

The clearest benefit is fewer large delays. This is not an improvement for every trip: at 10 mph, 121 trips improve, 146 worsen and 287 are unchanged in final lateness. The largest individual worsening is 100.69 seconds. At 15 mph, 16 improve, nine worsen and 529 are unchanged; the largest worsening is 99.78 seconds. Coordination changes the order of shared-track movements and platform use, so delays can move between trains. Literal zero lateness remains unmet.

Each complete simulation, including warm-up, performs 35 coordinated yard exits. Five begin while the intended platform is occupied; four of those are on the scored day. All 35 finish, and no claims or exit requests remain open. Even when a platform is initially free, separating the two yard phases avoids reserving its approach throughout the intermediate preparation.

## Validation and review

- 101 tests pass, including staging behind an occupied platform, preventing a competing arrival from taking it, two yard requests, an occupant needing the yard, a delayed departure, future-time wake-up, required preparation, and disabling coordination.
- Full runs finish all 25 vehicle programs and storage. Reservation audits find no conflicts; trajectory checks find no uncovered body samples or invalid motion bounds. Stopping-distance checks pass.
- Every recorded claim is checked for non-overlap, at least 60 seconds between its phases, and at least 120 seconds between platform arrival and the next passenger departure.
- The base profile was also run at half-second steps. Exact differences are in the linked verification file.
- Turning coordination off reproduces the previous base-profile metrics. The off switch is `--no-terminal-coordination`; those results have a separate output directory.
- A review found and fixed the combined empty-movement log recording only the start of its second phase. A regression now checks that it records the first phase. The full profiles and half-second run were repeated after that correction.
- Trip identifiers, scheduled times, assigned vehicles, origins and destinations match the saved comparison inputs. Data and operating-configuration hashes are unchanged.

These are simulation checks under the documented assumptions. They do not validate actual NYCT operating rules, disruptions, seven-day or 28-day service, passenger transfers, or readiness for RL comparisons. Full Stage 2 remains open.

## Files and reproduction

- [Before/after metrics and per-trip trade-offs](coordination_investigation/comparison.json)
- [Repeat, input and smaller-step checks](coordination_investigation/verification.json)
- [10 mph preparation checks](coordination_investigation/base_10mph_claim_checks.json)
- [15 mph preparation checks](coordination_investigation/comparison_15mph_claim_checks.json)
- [Coordinator](scripts/terminal_coordination.py)
- [Regression tests](tests/test_terminal_coordination.py)

```sh
rtk proxy outputs/mta_stage1/.venv/bin/python -m pytest outputs/mta_stage1/tests -q
rtk proxy outputs/mta_stage1/.venv/bin/python outputs/mta_stage1/scripts/run_physical_baseline.py --profile base_10mph
rtk proxy outputs/mta_stage1/.venv/bin/python outputs/mta_stage1/scripts/run_physical_baseline.py --profile comparison_15mph
rtk proxy outputs/mta_stage1/.venv/bin/python outputs/mta_stage1/scripts/run_physical_baseline.py --profile base_10mph --step-s 0.5
rtk proxy outputs/mta_stage1/.venv/bin/python outputs/mta_stage1/scripts/run_physical_baseline.py --profile base_10mph --no-terminal-coordination
rtk proxy outputs/mta_stage1/.venv/bin/python outputs/mta_stage1/scripts/report_terminal_coordination.py
```
