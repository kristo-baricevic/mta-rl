# MTA railway reinforcement-learning research

An L-line physical simulator and validated timetable-following baseline, providing the starting point for railway RL and passenger-transfer experiments.

## Frozen baseline v1

The accepted baseline keeps the published timetable and 25-train fleet. All 554 trips depart exactly on time; 552 finish within 30 seconds and all finish within one minute. Average final-arrival lateness is 0.42 seconds. Continuous 48-hour and half-second-step confirmations pass. The recorded test suite has 124 passing tests.

Operating speeds, terminal preparation and some protection rules are explicitly labeled research assumptions, not verified MTA operating instructions. Some intermediate-stop delays remain. No RL policy has been trained in this version.

- [Full results, assumptions and limitations](mta_stage1/CALIBRATED_BASELINE.md)
- [Source and input documentation](mta_stage1/README.md)
- [Baseline identity, checksums and accepted runs](baselines/l-only-nominal-v1-2026-11-22/freeze.json)
- [Implementation plan](docs/2026-11-16-mta-rl-implementation.md)
- [Technical reference](docs/2026-11-16-mta-rl-technical-reference.md)

The `mta_stage1/` tree is an exact extraction of the frozen package, including historical diagnostics. The three accepted runs are `calibrated_service_24h`, `calibrated_service_24h_step0.5s` and `calibrated_service_48h`; other development runs are not accepted reference results.

## Verify and run

Use the Python version and pinned dependencies recorded in [the package](mta_stage1/pyproject.toml) and [requirements.lock](mta_stage1/requirements.lock). The local virtual environment and raw supplemental downloads are excluded; processed simulator inputs are included.

```bash
rtk proxy python3 mta_stage1/scripts/check_bundle.py
rtk proxy python3 mta_stage1/scripts/report_calibrated_baseline.py
rtk proxy python3 -m pytest mta_stage1/tests -q
rtk proxy python3 mta_stage1/scripts/run_calibrated_baseline.py
```

Run simulations and tests in a working checkout: some commands write result files. Preserve the baseline tag and release; create a new version if reference assumptions or results change.

The exact original ZIP is a release asset, kept out of Git history. Download and verify it with:

```bash
rtk proxy gh release download l-only-nominal-v1-2026-11-22 --repo kristo-baricevic/mta-rl --pattern '*.zip' --dir baselines/l-only-nominal-v1-2026-11-22
rtk proxy python3 baselines/l-only-nominal-v1-2026-11-22/verify.py
```

Some historical documents retain local paths from the original workspace. Those paths describe provenance; they are not required locations for running the included simulator.
