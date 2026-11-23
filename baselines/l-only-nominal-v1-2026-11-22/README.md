# Frozen L-only nominal baseline v1

Reference: **l-only-nominal-v1-2026-11-22**. Profile: `calibrated_service`.

This read-only snapshot contains the validated simulator code, processed inputs, settings, tests, results and reports. The 24-hour reference completes all 554 trips with exactly on-time first departures; 552 final arrivals are within 30 seconds. Continuous 48-hour and half-second confirmation runs pass. The recorded test suite has 124 passing tests. Operating assumptions remain assumptions, not verified MTA instructions.

- Archive: [l-only-nominal-v1-2026-11-22.zip](l-only-nominal-v1-2026-11-22.zip)
- Settings, run metrics and archive checksum: [freeze.json](freeze.json)
- Verification: [verify.py](verify.py)
- SHA-256: `21c801b472e1f980d22a8e51b00e5c1fa395d705321c7b9217bf5fc39f098ce9`

Verify without modifying or rerunning the simulation:

```bash
rtk proxy python3 "/Users/kristo/Documents/Codex/2026-11-09/you/outputs/baselines/l-only-nominal-v1-2026-11-22/verify.py"
```

For future experiments, extract into a separate working directory or continue editing `outputs/mta_stage1`. **Do not overwrite this archive or its reference results.** Compare new results against the three accepted run folders listed in `freeze.json`; other archived development runs are historical. Any revised baseline gets a new version and a recorded comparison to v1.

The virtual environment, caches and raw supplemental downloads are excluded. Processed inputs and dependency records needed by the simulator are included; original raw sources remain at their recorded local locations. Read-only file permissions prevent ordinary accidental edits; checksums detect changes.
