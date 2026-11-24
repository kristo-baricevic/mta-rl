# Common controller interface implementation

Scope: Task 2.2 non-learning controller interface. Preserve the frozen reference and prior comparison work. Implement immutable decision/action records, shared timetable and maximum-speed controllers, reset/step on the existing event engine, separate output locations, and exact full-day reference checks.

1. Test action validation, native stepping, reset isolation and distinct controller behavior with a small physical fixture.
2. Implement controller records and adapters; expose one existing engine advance operation without changing its time/event ordering.
3. Run the full tests and a full-day timetable run through reset/step. Compare all trips, stops, movements and protection waits exactly against v1. Check maximum-speed output against its prior experiment.
4. Review the diff and document results/limitations.

Ruling: Keep the existing event-driven, before-movement speed decisions for this baseline interface. Fixed 20-second in-motion RL actions, holding, rewards and learning observations belong to Stage 3; introducing them now would alter the frozen control timing. This interface supports speed requests on prescribed movement options, not passenger route or arbitrary train-track choices.
Ruling: Use a main-agent review because the user requires single-agent work. Do not delegate or alter the original frozen archive/tag.

Verification ledger:
- RED: new interface tests failed collection because the interface did not yet exist.
- GREEN: initial 8 interface tests passed after implementation; native stepping exactly matched the original engine in the physical fixture.
- Review added immutable-observation, action-order, unexpected-stop, export-protection and exact-cutoff checks. All 13 interface tests passed.
- Final full suite: 137 passed in 27.02 seconds.
- Full timetable run: exact equality for all 554 scored trips, 22,645 stop records, 22,945 movements, 22,945 protection waits, 995 duties, 1,097 terminal/yard waits and final positions/claims/deferrals/protection/path records.
- Full maximum-speed run: exact equality against the previous comparison experiment for the same records.
- Both runs have zero occupancy, body-protection and motion-bound errors; all 25 vehicles finish storage. Runtime and interface hashes match the saved results.
- Frozen archive verified: 1,193 files; SHA-256 unchanged.
- Main-agent diff/contract review completed. No unresolved blocking findings. `git diff --check` passed.

