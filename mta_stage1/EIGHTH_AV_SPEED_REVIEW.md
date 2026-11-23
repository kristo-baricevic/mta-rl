**Current update:** [10 mph base, 15 mph comparison and first timetable timing run](TIMETABLE_BASELINE.md). Preparation remains 120 seconds. Earlier 5 m/s crossover settings and 22.69-second shortfalls are historical; the new maximum is 28.53 seconds. Physical simulation checks remain open.

# 8 Av speed and terminal-rule review

Reviewed November 21, 2026.

**We found published NYCT rules, but not a current 8 Av crossover speed chart or terminal instruction sheet.** The evidence does not justify raising the existing 5 m/s assumption. The largest timing mismatch is an arrival into track 1, not every terminal movement.

## What the documents establish

The January 2016 NYCT employee rulebook is an agency document hosted by TWU Local 100. Its age matters: this review has not established which later bulletins amend it.

| Document location | Finding | What it means for this project |
|---|---|---|
| Rule 2.39(h), printed p. 39 | Diverging switches have a general 10 mph limit unless a sign gives another speed. | This is not proof of the current Q11/Q13 limit. Our 5 m/s is 11.18 mph, slightly higher. |
| Rules 2.39(i), 6.01(b), 6.16; pp. 39, 176, 181 | The general bumper-terminal entry rule has exceptions; CBTC rules take precedence when conflicting, and terminal entry must respect the display's recommended speed. | A single constant speed does not reproduce the actual terminal approach. |
| Rules 6.03(g), 6.04(a), pp. 177–178 | Manual operation remains under train protection. Taking over at a terminal requires brake tests; automatic operation can resume at the next station if conditions permit. | Terminal departure needs a distinct procedure, not an assumption of uninterrupted automatic operation. |
| Rule 6.05, p. 179 | The CBTC display takes precedence over the schedule card. | A late train cannot exceed the permitted speed to catch up. |

[Original rulebook](https://www.twulocal100.org/sites/twulocal100.org/files/nyct_rules__regulations_2016_optimized.pdf). A complete downloaded copy, selected-page text and reviewed page images are in `research_8av/`. No current terminal preparation duration, crew-change arrangement or platform-assignment sequence was established from these rules. The model's 120-second preparation remains an assumption.

The New York State Public Transportation Safety Board report for **case 7983, April 18, 2004**, records specific historical signal settings on Q2 at 8 Av: Q2-15W's timer was set to constrain speed below 15 mph, and Q2-16W's below 10 mph. These describe the approach involved in that incident, not a current crossover authorization. Do not treat the operator's reported speed as the permitted speed. The incident predates full CBTC operation.

[PTSB report](https://www.dot.ny.gov/divisions/operating/osss/ptsb-repository/rail-reports/7983%20Grade%20Crossing%20Case.pdf), PDF p. 2. Read through the web tool; the local download failed. The failed request is retained in the source log.

The **September 2013 FTA Report 0045**, Appendix A, printed p. 142, says NYCT's CBTC technical specifications contained track alignment, gradients, civil speed limits, station stopping times, terminal configurations and train-performance parameters. It does not reproduce an 8 Av route-specific speed table there. This identifies the sort of record needed; the line-wide maximum is not a crossover limit.

[FTA report](https://www.transit.dot.gov/sites/fta.dot.gov/files/docs/FTA_REPORT_No._0045.pdf); [official library mirror](https://rosap.ntl.bts.gov/view/dot/29266/dot_29266_DS1.pdf). The mirror's extracted web title says Report 0006, but its cover identifies Report 0045. Both local downloads returned HTTP 403; web-indexed text was available.

## What changing only crossover speed does

Re-ran the existing clear-track calculation with the same path, stopping positions, 155 m clearance envelope, acceleration, braking and mainline speed. Only the segments previously capped at 5 m/s change. These are **model sensitivity cases, not verified operating speeds**.

| Speed case | Arrival via crossover: time needed / 60 s available | Departure via crossover: time needed / 90 s available |
|---|---:|---:|
| 10 mph: general-rule comparison | 88.53 s / **28.53 s short** | 98.41 s / **8.41 s short** |
| 11.18 mph: existing 5 m/s assumption | 82.69 s / **22.69 s short** | 92.55 s / **2.55 s short** |
| 15 mph: hypothetical | 69.89 s / **9.89 s short** | 79.71 s / fits this individual check |
| 20 mph: hypothetical | 60.34 s / **0.34 s short** | 70.11 s / fits this individual check |

Holding everything else fixed, the calculated crossover-speed threshold is approximately 20.24 mph for the arrival and 11.79 mph for the departure. These values are mathematical results, **not recommendations to use those speeds**. The actual terminal approach profile, brake-test movement, signal waits and other trains could add time; those effects are not newly modeled here.

The departure calculation includes the existing 10-second allowance at the next stop and compares departure-to-departure times. The arrival calculation compares departure at 6 Av to arrival at 8 Av. Terminal preparation occurs before the origin departure and is not added again inside either travel interval. The script checks that the existing-speed results reproduce the saved audit exactly.

This confirms that the crossover-speed assumption materially affects the mismatch. It does not prove it is wrong. Geometry, platform stopping positions, acceleration/braking assumptions and the meaning/precision of the public schedule times still need checking. A faster crossover alone would need a substantial, currently unsupported increase to make the 60-second arrival fit.

## Decisions and completion checks

- [x] Obtain and inspect the original published general switch and CBTC terminal rules.
- [x] Separate historical signal settings from current operating authority.
- [x] Reproduce the original timing result and measure speed sensitivity.
- [ ] Obtain the applicable November 2026 speed restrictions for the 8 Av L terminal's Q11/Q13 routes, including the restriction start/end positions.
- [ ] Obtain the CBTC terminal approach/departure speed profiles and current terminal instructions, including brake tests, turnback preparation and track assignments.
- [ ] Verify platform stop-marker positions and compare the public 6 Av–8 Av times with working timetable or observed trip timing.
- [ ] Run the complete terminal with the fixed fleet and shared-track constraints.

The existing model inputs and their 5 m/s assumption remain unchanged, rather than being relabeled as verified. The global simulator-readiness check remains false. An operationally faithful model will need separate switch restrictions, terminal approach behavior and departure procedures; a blanket speed increase is not an evidence-backed resolution.

## Exact records still needed

Request the current and November 2026-effective NYCT Canarsie Line special instructions, speed restriction sheets, and terminal operating instructions for 8 Av; the Q11/Q13 crossover route limits and limit boundaries; and releasable portions of CBTC technical specifications giving terminal approach/departure speed profiles, train-performance assumptions, stopping positions and preparation requirements. Working timetable timing points and precision for 6 Av–8 Av would help determine whether the public 60-second interval is appropriate for a second-by-second feasibility test.

The [MTA FOIL page](https://www.mta.info/transparency/foil) provides a channel for requesting specific records. **No request has been submitted.** Public searches covered MTA documents, government investigations, the NYCT rulebook, FTA technical reports, and searches for the named switches and local speed profiles. Searches did not establish that the missing records are publicly downloadable or that no such records exist.

## Reproduce the calculation

From the workspace root:

```sh
rtk proxy outputs/mta_stage1/.venv/bin/python outputs/mta_stage1/scripts/check_8av_speed_sensitivity.py
```

Results: `research_8av/speed_sensitivity.csv` and `.json`. Download provenance: `research_8av/sources.json`.
