# 8 Av terminal demonstration — 22 November 2026

**No operating rules changed.** This demonstration uses the existing 10 mph crossover assumption, 120-second terminal preparation, prescribed paths, motion model and protection rules. Platform numbers are the model’s physical track/platform labels, not a claim about passenger signage.

The main finding: in the busiest scheduled hour, most late arrivals come from a terminal path that takes longer than the timetable allows, not from trains waiting for each other. A separate, short crossover conflict is visible and fully traced.

![One-train and two-train timelines](terminal_demonstration/terminal_examples.png)

## 1. One train, no traffic

Controlled example: leave 6 Av at 00:00, arrive at 8 Av at 01:00, depart at 03:00, and reach 6 Av at 04:30. The 60-second incoming and 90-second outgoing allowances match the scored timetable; the two-minute terminal stay deliberately tests the minimum preparation. These four times are a synthetic fixture, not a claim about a particular paired MTA trip.

| Event, seconds from start | Platform 1 | Platform 2 |
|---|---:|---:|
| Actual 8 Av arrival | 88.53 | 51.50 |
| Arrival lateness | 28.53 | 0.00 |
| Preparation finished | 208.53 | 171.50 |
| Actual departure | 208.53 | 180.00 |
| Departure lateness | 28.53 | 0.00 |
| Actual return to 6 Av | 260.03 | 268.41 |
| Lateness on return to 6 Av | 0.00 | 0.00 |
| Time blocked by another train | 0.00 | 0.00 |

Platform 1 takes **88.53 seconds at the permitted maximum speeds**, against a 60-second allowance: the 28.53-second shortfall exists with no other train present. Preparation then pushes departure 28.53 seconds late in this minimum-turnaround example. Its faster outgoing path recovers that lateness before 6 Av.

Platform 2 has no lateness in this example. Its minimum incoming travel is 46.98 seconds; the existing timetable-following speed rule actually takes 51.50 seconds. Minimum time and actual time are different because the controller slows down when it can still meet the schedule. No early departure is permitted.

## 2. Two trains

Train A starts prepared at 8 Av. Train B starts at 6 Av. Both request movement at second zero. B enters platform 2 in both examples. A continues past 6 Av after its stop, so it does not become an artificial obstruction there. The fixture contains exactly two physical trains; no train is removed after a movement.

| Arrangement | B waits | B arrives | B arrival lateness |
|---|---:|---:|---:|
| A leaves platform 1; B enters platform 2 on the parallel track | 0.00 s | 51.50 s | 0.00 s |
| A crosses out of platform 2; B needs that same track | 57.62 s | 104.60 s | 44.60 s |

In the conflicting example, the recorded blocker is train A’s reservation of track 2 and the terminal crossover. The last blocking reservation clears at **57.62 seconds**. B then travels for 46.98 seconds and arrives at 104.60 seconds, or 44.60 seconds late. Its preparation finishes at 224.60 seconds; it departs then and reaches 6 Av at 313.01 seconds, 43.01 seconds after the target. The delay is carried forward explicitly.

This wait is imposed by our existing protection model, which requires the terminal path and exit to be available before entry. It is **not** a verified real-world minimum separation. Separate-track movements did not block each other in the other example.

## 3. Busiest scheduled hour: Monday 16 November, 08:00–09:00 New York time

The hour was selected by the largest scheduled 8 Av arrival count, with the earliest hour breaking a tie. It contains **20 arrivals and 20 departures**. All 25 trains, initial positioning, the Sunday warm-up and preceding Monday service were replayed. The terminal was not reset or started empty at 08:00. Full-day duties remained available after the demonstration.

The instrumented replay exactly matches **13,122 saved baseline movements**, including choices and timestamps, through the selected hour. All 20 input/runtime file hashes checked against that baseline are unchanged.

- Ten arrivals used platform 1. Each left 6 Av on time, waited **zero seconds**, and arrived **28.53 seconds late** because of the incoming movement time.
- Nine platform 2 arrivals were on time with no wait.
- One platform 2 arrival waited **21.49 seconds** and arrived **8.47 seconds late**.
- Nineteen departures left on schedule. One waited **23.87 seconds** for a conflicting arrival; it reached 6 Av **22.28 seconds late**.

### The conflict, step by step

| Time | What happens |
|---|---|
| 08:38:00 | L003 leaves 6 Av for platform 1. Its planned platform 2 is occupied by L012, whose departure is scheduled for 08:39. The current fallback uses platform 1. |
| 08:39:00 | L012 requests its departure from platform 2. L003 still reserves the shared crossover, so L012 waits. |
| 08:39:23.87 | L003 releases the last blocking crossover reservation. L012 starts departing: 23.87 seconds late. |
| 08:39:28.53 | L003 stops at platform 1, 28.53 seconds late solely because its approach takes 88.53 seconds. |
| 08:40:00 | L010 requests arrival. Platform 1 is occupied by L003; the route to platform 2 is still blocked by L012’s departure. |
| 08:40:21.49 | L012 clears the last reservation blocking the platform 2 approach. L010 starts moving. |
| 08:40:52.28 | L012 reaches 6 Av, 22.28 seconds late. |
| 08:41:08.47 | L010 arrives at platform 2, 8.47 seconds late. Its 21.49-second wait was partly absorbed by the 60-second allowance minus 46.98 seconds of motion. |
| 08:42:00 / 08:45:00 | L003 and L010 depart on schedule. Their terminal stays absorb their arrival lateness; no extra rule is applied. |

The fallback at 08:38 is not, by itself, proof of a bad decision: its preferred platform really is occupied. Waiting for that platform would also consume time. This demonstration does not claim another platform sequence is feasible or optimal.

### Complete busy-hour movement table

“Start” is departure from 6 Av for incoming trips, or departure from 8 Av for outgoing trips. “End” is arrival at the other station. Preparation completion is shown for outgoing trips. “Blocked” excludes waiting for the scheduled departure and mandatory preparation.

| Train / movement | Platform | Scheduled start | Actual start | Preparation complete | Scheduled end | Actual end | Blocked | End lateness |
|---|---:|---|---|---|---|---|---:|---:|
| L014 into 8 Av | 1 | 08:01:00.00 | 08:01:00.00 | — | 08:02:00.00 | 08:02:28.53 | 0.00 s | 28.53 s |
| L009 out to 6 Av | 2 | 08:02:30.00 | 08:02:30.00 | 07:59:51.49 | 08:04:00.00 | 08:03:58.41 | 0.00 s | 0.00 s |
| L020 into 8 Av | 2 | 08:05:00.00 | 08:05:00.00 | — | 08:06:00.00 | 08:05:51.49 | 0.00 s | 0.00 s |
| L014 out to 6 Av | 1 | 08:06:30.00 | 08:06:30.00 | 08:04:28.53 | 08:08:00.00 | 08:07:35.31 | 0.00 s | 0.00 s |
| L007 into 8 Av | 1 | 08:08:00.00 | 08:08:00.00 | — | 08:09:00.00 | 08:09:28.53 | 0.00 s | 28.53 s |
| L020 out to 6 Av | 2 | 08:10:00.00 | 08:10:00.00 | 08:07:51.49 | 08:11:30.00 | 08:11:28.41 | 0.00 s | 0.00 s |
| L019 into 8 Av | 2 | 08:11:00.00 | 08:11:00.00 | — | 08:12:00.00 | 08:11:51.49 | 0.00 s | 0.00 s |
| L007 out to 6 Av | 1 | 08:13:00.00 | 08:13:00.00 | 08:11:28.53 | 08:14:30.00 | 08:14:05.31 | 0.00 s | 0.00 s |
| L006 into 8 Av | 1 | 08:14:00.00 | 08:14:00.00 | — | 08:15:00.00 | 08:15:28.53 | 0.00 s | 28.53 s |
| L019 out to 6 Av | 2 | 08:16:00.00 | 08:16:00.00 | 08:13:51.49 | 08:17:30.00 | 08:17:28.41 | 0.00 s | 0.00 s |
| L002 into 8 Av | 2 | 08:17:00.00 | 08:17:00.00 | — | 08:18:00.00 | 08:17:51.49 | 0.00 s | 0.00 s |
| L006 out to 6 Av | 1 | 08:19:00.00 | 08:19:00.00 | 08:17:28.53 | 08:20:30.00 | 08:20:05.31 | 0.00 s | 0.00 s |
| L011 into 8 Av | 1 | 08:20:00.00 | 08:20:00.00 | — | 08:21:00.00 | 08:21:28.53 | 0.00 s | 28.53 s |
| L002 out to 6 Av | 2 | 08:22:00.00 | 08:22:00.00 | 08:19:51.49 | 08:23:30.00 | 08:23:28.41 | 0.00 s | 0.00 s |
| L021 into 8 Av | 2 | 08:23:00.00 | 08:23:00.00 | — | 08:24:00.00 | 08:23:51.49 | 0.00 s | 0.00 s |
| L011 out to 6 Av | 1 | 08:25:00.00 | 08:25:00.00 | 08:23:28.53 | 08:26:30.00 | 08:26:05.31 | 0.00 s | 0.00 s |
| L001 into 8 Av | 1 | 08:26:00.00 | 08:26:00.00 | — | 08:27:00.00 | 08:27:28.53 | 0.00 s | 28.53 s |
| L021 out to 6 Av | 2 | 08:28:00.00 | 08:28:00.00 | 08:25:51.49 | 08:29:30.00 | 08:29:28.41 | 0.00 s | 0.00 s |
| L022 into 8 Av | 2 | 08:29:00.00 | 08:29:00.00 | — | 08:30:00.00 | 08:29:51.49 | 0.00 s | 0.00 s |
| L001 out to 6 Av | 1 | 08:31:00.00 | 08:31:00.00 | 08:29:28.53 | 08:32:30.00 | 08:32:05.31 | 0.00 s | 0.00 s |
| L017 into 8 Av | 1 | 08:32:00.00 | 08:32:00.00 | — | 08:33:00.00 | 08:33:28.53 | 0.00 s | 28.53 s |
| L022 out to 6 Av | 2 | 08:34:00.00 | 08:34:00.00 | 08:31:51.49 | 08:35:30.00 | 08:35:28.41 | 0.00 s | 0.00 s |
| L012 into 8 Av | 2 | 08:35:00.00 | 08:35:00.00 | — | 08:36:00.00 | 08:35:51.49 | 0.00 s | 0.00 s |
| L017 out to 6 Av | 1 | 08:37:00.00 | 08:37:00.00 | 08:35:28.53 | 08:38:30.00 | 08:38:05.31 | 0.00 s | 0.00 s |
| L003 into 8 Av | 1 | 08:38:00.00 | 08:38:00.00 | — | 08:39:00.00 | 08:39:28.53 | 0.00 s | 28.53 s |
| L012 out to 6 Av | 2 | 08:39:00.00 | 08:39:23.87 | 08:37:51.49 | 08:40:30.00 | 08:40:52.28 | 23.87 s | 22.28 s |
| L010 into 8 Av | 2 | 08:40:00.00 | 08:40:21.49 | — | 08:41:00.00 | 08:41:08.46 | 21.49 s | 8.47 s |
| L003 out to 6 Av | 1 | 08:42:00.00 | 08:42:00.00 | 08:41:28.53 | 08:43:30.00 | 08:43:05.31 | 0.00 s | 0.00 s |
| L023 into 8 Av | 1 | 08:43:00.00 | 08:43:00.00 | — | 08:44:00.00 | 08:44:28.53 | 0.00 s | 28.53 s |
| L010 out to 6 Av | 2 | 08:45:00.00 | 08:45:00.00 | 08:43:08.46 | 08:46:30.00 | 08:46:28.41 | 0.00 s | 0.00 s |
| L016 into 8 Av | 2 | 08:46:00.00 | 08:46:00.00 | — | 08:47:00.00 | 08:46:51.49 | 0.00 s | 0.00 s |
| L023 out to 6 Av | 1 | 08:48:00.00 | 08:48:00.00 | 08:46:28.53 | 08:49:30.00 | 08:49:05.31 | 0.00 s | 0.00 s |
| L015 into 8 Av | 1 | 08:49:00.00 | 08:49:00.00 | — | 08:50:00.00 | 08:50:28.53 | 0.00 s | 28.53 s |
| L016 out to 6 Av | 2 | 08:51:00.00 | 08:51:00.00 | 08:48:51.49 | 08:52:30.00 | 08:52:28.41 | 0.00 s | 0.00 s |
| L005 into 8 Av | 2 | 08:52:00.00 | 08:52:00.00 | — | 08:53:00.00 | 08:52:51.49 | 0.00 s | 0.00 s |
| L015 out to 6 Av | 1 | 08:54:00.00 | 08:54:00.00 | 08:52:28.53 | 08:55:30.00 | 08:55:05.31 | 0.00 s | 0.00 s |
| L009 into 8 Av | 1 | 08:55:00.00 | 08:55:00.00 | — | 08:56:00.00 | 08:56:28.53 | 0.00 s | 28.53 s |
| L005 out to 6 Av | 2 | 08:57:00.00 | 08:57:00.00 | 08:54:51.49 | 08:58:30.00 | 08:58:28.41 | 0.00 s | 0.00 s |
| L004 into 8 Av | 2 | 08:58:00.00 | 08:58:00.00 | — | 08:59:00.00 | 08:58:51.49 | 0.00 s | 0.00 s |
| L009 out to 6 Av | 1 | 08:59:30.00 | 08:59:30.00 | 08:58:28.53 | 09:01:00.00 | 09:00:35.31 | 0.00 s | 0.00 s |

## Checks, scope and next decision

The suite passes **117 tests**. All four small fixtures finish their movements with no track-ownership, sampled train-body-coverage or motion-bound errors. The busy replay has no track-ownership conflicts and exactly matches the existing baseline prefix. This is research-model validation, not actual signaling validation.

A first diagnostic attempt paused the engine at the capture boundary and failed the exact-trace comparison. That attempt was rejected. The retained run runs continuously and reconstructs the boundary positions afterward; the observer only reads state after ordinary dispatch. No production engine or operating rule was changed.

The next decision should address the **60-second scheduled incoming allowance versus the assumed 88.53-second crossover approach**, separately from the two short blocked movements above. Do not describe the ten path-limited arrivals as a queue or try to remove their delay by adjusting train-following rules. Further terminal planning must account for both incoming and outgoing paths and demonstrate an improvement on this sequence. No new dispatcher or speed assumption has been implemented here.

Files: [small examples](terminal_demonstration/small_cases.json), [full busy-hour trace](terminal_demonstration/busy_sequence.json), [spreadsheet-ready movement table](terminal_demonstration/busy_sequence.csv), [baseline equality check](terminal_demonstration/observation_check.json), [unchanged input hashes](terminal_demonstration/baseline_input_check.json). All timestamps in the readable table use America/New_York; raw JSON/CSV times use UTC epoch seconds.

Reproduce from this package: `rtk proxy .venv/bin/python scripts/terminal_demonstration.py --busy`, then `rtk proxy .venv/bin/python scripts/render_terminal_demonstration.py`.
