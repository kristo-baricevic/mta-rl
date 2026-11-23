**Latest L-only review:** [Operating inputs and completion checks](L_OPERATING_REVIEW.md). This supersedes the earlier L-only assumption and candidate-link status below; original source findings remain unchanged.

# New data and source checks — 21 November 2026

## What we downloaded and added

| Input | Result | What it can tell us |
|---|---|---|
| MTA station records | All stations, with a checked crosswalk for the 24 L stations | Official station and station-complex identifiers; avoids counting a transfer complex twice |
| MTA station outlines | 520 outlines; 26 candidate matches covering all 24 L stops | Station footprints, including overlapping lines/floors; **not individual platform boundaries** |
| Official historical platform table | 40 physical-platform records at all 24 L stops | Platform types and lengths reported in 2008, credited to NYCT |
| October 2026 passenger demand | 1,390,257 origin/destination/day/hour records | MTA's estimated average demand for trips starting or ending at an L station complex |
| October hourly entries | 17,664 station-complex/hour records | Actual fare-entry totals, aggregated across payment types; 192 complex-hours have no returned record |
| L operating schedules | 91,889 stop/location rows, 4,318 trip candidates, August 15–22 | Planned tracks, passenger and non-passenger movements, next-trip times |
| Operating and modeling documentation | Schedule dictionaries, demand methodology, 2016 rulebook, 2008 planning study | Definitions and limits needed to interpret the records |

Raw downloads, URLs, retrieval times, and SHA-256 hashes are in `sources_20261121/`. The consolidated download log is `data/supplement_source_manifest.json`. HTTP errors and empty queries are retained in that log, not represented as successful data acquisitions. Download times are UTC; some are dated November 22 UTC / November 21 New York.

## Platform and drawing review

I visually checked Table 3-G on **printed page 58** of the [NYC Planning Broadway Junction study](https://www.nyc.gov/assets/planning/download/pdf/plans/transportation/broadway_junction_complete.pdf). The saved rendering is `sources_20261121/platform_table_page58.png`. The Broadway Junction row lists a 546-foot island and a 540-foot Canarsie-bound side platform. These are two physical platforms, not two interchangeable train stopping edges. Feet in this table are converted using 0.3048 metres per foot; they are not the US survey feet used in our track GIS.

I compared those records with the [Subways.io database](https://map.subs.nyc/), version 8.3.6 Beta. **Fourteen stations have differing sets of length values.** Some differences may reflect platform-edge versus whole-platform measurements; their cause is not established. DeKalb's L record has four platform entries, including track 3, despite describing a two-track station. It must not be imported automatically. A source tag saying “print” or “ocr” does not by itself supply a dated, reviewed drawing. The comparison is in `data/l_platform_source_review.csv`. Subways.io is secondary evidence, not NYCT approval.

I also visually inspected the two original signal drawings already in the archive:

- `research_deep_dive/canarsie_8av_historical_view.png`: drawing dated November 29, 1965. It shows the 8 Av/6 Av island platforms, the terminal crossover, and the track arrangement through Union Square, 3 Av and 1 Av.
- `research_deep_dive/canarsie_rockpark_historical_view.png`: drawing dated September 2, 1968. It shows the East 105 St approach, crossover, Rockaway Parkway island platform and separate yard tracks.

They establish historical arrangements, not today's switch permissions, signal rules or precise stopping positions. The old drawing uses P-track labels near Canarsie; the GIS uses BMT-Q identifiers. The downloaded August schedule also uses both P and Q track labels. Those names require a location-specific crosswalk; replacing every P with Q would be unjustified. No track connection or direction has been enabled by these downloads.

The new `l_station_envelope_candidates` table retains overlapping matches at 8 Av and 6 Av. It does not select a platform by whichever polygon appears first. All 24 L station centres lie inside at least one downloaded outline.

## Passenger demand: useful, but not a transfer count

Sources: [MTA origin/destination estimates](https://data.ny.gov/d/28vm-gjqr), [hourly entries](https://data.ny.gov/d/5wq4-mkjj), [station identifiers](https://data.ny.gov/d/39hk-dx4f), [station outlines](https://data.ny.gov/d/vkng-7ivg). Their overview and dictionary PDFs were downloaded.

The origin/destination values are **October averages for each weekday and hour**, not individual observed trips. MTA infers destinations from later taps/swipes. Its representative timestamp uses the first full week of the month; it does not mean that only that week was measured. Our normalized table keeps month, weekday and hour instead of presenting that representative timestamp as an actual journey time.

Both origins and destinations touching L complexes are included, with L-to-L pairs counted once. Four initial downloads reached their row limit; those were downloaded again with a larger limit. Every final partition is below its requested limit and checked for duplicate keys, valid hours, nonnegative counts, the correct month and the correct complex.

An entry at Union Square may use N/Q/R/W/4/5/6 rather than L. Route choice still needs a separate model. This slice also omits trips between two non-L complexes, even when their route passes through L. It is **not complete demand for the expanded system**. The previous arbitrary 50/50 direct/transfer split is no longer the proposed base input; capacity-scaled demand remains an optional synthetic stress test.

Hourly entries contain 192 missing complex-hours out of 17,856 possible. These are recorded as absent, not silently filled with zero. The source's `transfers` column counts fare transfers such as bus-to-subway transfers; it does **not** measure passengers changing subway trains. We renamed the field `fare_transfers` to make that distinction explicit.

## Operating schedules: a real improvement, with checks still needed

[MTA Subway Schedules 2026](https://data.ny.gov/d/g8es-h7gb) contains track assignments and next-trip fields that are absent from our passenger GTFS archive. The downloaded overview documents a **90-day publication delay**. The newest L service date returned was August 22, 2026. We downloaded eight dates, August 15–22, including the latest boundary date; we do not assume that boundary date is complete.

The records include 3,930 passenger-trip candidates, 183 trips into storage, 160 trips coming into service, and 45 repositioning trips. Trip identity retains service date, train ID, base schedule number and supplement number. No repeated stop order was found within those candidate trip identities. The original nullable arrival/departure fields are preserved: a missing arrival time is not a zero-length station stop.

Of 4,318 trips, 4,027 have a published next-trip time. Matching time, next-trip type and destination/origin finds:

- **3,757 unique candidate links** with nonnegative time between trips;
- **107 raw next-trip timestamps earlier than the preceding trip finishes**, including apparent midnight-date problems;
- **115 unmatched next-trip references**;
- **48 links missing the preceding trip’s end time**, so the gap cannot be checked;
- **291 trips without a next-trip time**.

These are candidate links, not an approved fleet plan. We retain the original times and flag them rather than silently adding a day. Some unmatched trips may be at the date boundary or involve storage; that needs investigation. The data does not identify the physical car serial numbers. August assignments are kept separate from November GTFS, whose trips and supplements differ.

Track direction counts are retained in `l_scheduled_track_direction_counts.csv`. The exceptions mean that a single rule such as “all northbound trains always use Q2” is insufficient. A permitted track path still needs to be checked station by station, including terminal movements.

The [end-to-end running-time dataset](https://data.ny.gov/d/sp9g-mzjh) returned **no L records** in this retrieval. A grouped coverage query returned only 15 GS rows. We saved that response and did not invent L calibration values from the catalogue description. The downloaded 2016 rulebook is historical reference, not confirmation of current L CBTC settings.

## Transfer walking times: the data exists in MTA models, but the table is still missing

Two official sources identify the input we need:

- The [Second Avenue Subway modeling appendix, printed D.1-12](https://www.mta.info/document/23156) describes measured platform-centre transfer walks in NYCT's model. The web copy was readable; direct downloads from both MTA hosts returned HTTP 403, recorded in the source log.
- The downloaded [Customer Journey-Focused Metrics overview](https://data.ny.gov/api/views/r7qk-6tcy/files/5cbd3068-979b-461b-a40d-56ad184c4823?download=true&filename=MTA_SubwayCustomerJourneyMetrics20152019_Overview.pdf) also says its path model uses transfer walking times. It distinguishes real elapsed time from penalties representing passengers' dislike of transfers.

Neither document supplies a current platform-to-platform time table for our L connections. We therefore retain the existing walking-time sensitivity assumptions, clearly labeled. We do not turn the published GTFS minimum transfer allowance into a measured walk, or treat a route-choice penalty as elapsed seconds.

The next specific source request would be the **transfer-link table used by NYCT's passenger assignment/customer journey model**, including origin and destination platforms, direction, elapsed walking seconds, accessibility route, survey date and any modeled penalties kept separately. We also need current L platform-end drawings, applicable terminal movement rules, and the explanation for midnight dates in `next_trip_time`. No messages or records requests have been sent.

## Rebuild and remaining work

`build_inputs.py` now integrates these saved downloads automatically. `integrate_supplement.py` can also rebuild only the supplemental tables. Rebuilds do not contact the internet. Download scripts are separate. Re-run `check_bundle.py` to check the saved output hashes.

The source copies remain in the local research folder. The compact ZIP includes the derived tables and source log, but excludes the raw download directory, including Subways.io's copyrighted database. Rebuilding the supplement requires the local raw downloads or reacquiring them with the download scripts.

**Still needed before simulation:** reviewed current train paths/platform stopping positions; completed vehicle and operating settings; a validated fleet with resolved date/link problems; a declared route-choice model; and measured walking times or accepted sensitivity assumptions. Stage 1 remains open.
