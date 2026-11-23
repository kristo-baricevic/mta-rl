# Canarsie yard and platform coordination

Implement the coordination authorized by the user, using the existing Python simulator. Keep passenger trips, vehicle assignments, speeds, preparation times and protection unchanged.

## Design

The present yard exit reserves the platform for its entire multi-phase movement. This forces the train to wait in its storage slot until the platform is clear, even when it could already be moving through the yard.

Split that prescribed movement at its existing full-train waiting position on the yard access track. Before starting, check that the destination platform is free or that its current occupant has a pending departure soon and can leave without using the yard path. Hold a dispatch claim on that platform once the first movement starts, so another arrival cannot take it. The claim is a planning restriction, not physical permission: both movements still acquire all required track resources. Preserve the intermediate preparation and terminal preparation times. Release the claim when the train reaches the platform.

This is chosen over simply moving all yard exits earlier (which can occupy platforms for too long) and over rewriting the fleet assignments (which would confound the dispatch comparison). It coordinates Canarsie yard exits with platform admissions; it is not a global timetable optimizer or a claim about actual MTA operating rules.

## Implementation and checks

1. Preserve the current results and runtime files for comparison.
2. Write fixtures for staging while a platform occupant departs, holding the destination against a competing arrival, waiting if the occupant needs the yard, maintaining preparation times, multiple yard requests, and safe waiting after a departure is delayed.
3. Add a small coordinator and optional dispatch hooks. Connect only the existing yard-to-Canarsie movements. Record claims and completed stages; retain an off switch for comparison.
4. Run all tests, the 10 mph and 15 mph full-day runs, and a half-second comparison. Inspect trip completion, final arrivals and first departures separately, plus physical checks and any open claims.
5. Review the resulting behavior and fix issues. Update completion checks and the package with measured benefits and limitations. Longer-horizon and disruption studies remain separate tasks.

## Completion

All five steps above are complete. Implemented in `outputs/mta_stage1/scripts/terminal_coordination.py`, with dispatch hooks in `physical_core.py`, integration in `run_physical_baseline.py`, and seven new regression cases in `tests/test_terminal_coordination.py`. All 101 project tests pass. Both speed profiles and the half-second base run were repeated; the disabled-coordination control reproduces the former base run. See [measured results and limitations](../mta_stage1/TERMINAL_COORDINATION.md).
