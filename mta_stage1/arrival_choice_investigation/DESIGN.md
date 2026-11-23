# Restore punctuality without reversing Canarsie coordination

The paired trip records show 144 arrivals lost zero lateness and 105 gained it, giving the reported net loss of 39. Of the losses, 133 arrive at 8 Av exactly 28.53025 seconds late. The slower arrival path takes 88.53025 seconds against a 60-second published interval; the faster path takes 46.97503 seconds at the same 10 mph crossover assumption.

Changing only the preference among currently free paths was insufficient. An observation run showed the faster platform occupied by waiting trains. L002's long terminal stay changed from platform 1 to platform 2 after coordination, occupying the faster platform from about 19:13 to its 22:14:30 departure. The trace found it blocking 44 arrivals in the diagnostic run.

## Retained approach

- Plan 8 Av platform preferences across published arrival-to-next-departure intervals. Overlapping stays use different platforms. Choose the orientation of each group that produces less predicted arrival lateness. This accounts for long waits between trips without changing the trips or train assignments.
- A plan is a preference, not permission to enter occupied track. If the preferred platform is unavailable, normally use another safe platform.
- Wait briefly when the blocker has a passenger departure due now that can acquire its path, or when all necessary releases of an already moving blocker are scheduled within 60 seconds. Do not wait for a departure still scheduled in the future or an indefinitely parked train.
- Cap this preference-based wait at 120 seconds, then permit fallback. These 60/120-second limits are proposed dispatch settings, not MTA rules; the existing 120-second physical terminal preparation remains separate and unchanged.
- Without a plan, prefer the safe path with less predicted arrival lateness. Keep original ordering when both can arrive on time.

The graph calculation only considers published platform occupation times; it does not prove junction feasibility. Groups requiring more than two simultaneous platforms are reported and left unplanned. Physical reservations remain authoritative, and every resulting train movement is checked.

## Approaches checked and rejected

The free-path preference alone improved the base zero-delay count only to 354. Adding preferences without allowing a departure to clear did not change that result. A fixed preference wait restored 401 zero-delay arrivals but caused repeated 104.6-second arrival delays while waiting for departures that were not yet due. That version is archived in `fixed_wait` and is not the retained rule.

## Acceptance

Compare all 554 requested trips in each speed profile, with the same fleet assignments and inputs. Restore at least the earlier zero-delay count, retain or improve the coordinated worst arrival and first-departure delays, and retain at least its count of arrivals within one minute. Also check physical protection, train conservation, preparation, claim completion, and a half-second base run. Do not redefine zero lateness or hide unfinished trips.
