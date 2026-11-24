# Several trains and passenger groups

Synthetic physical-train fixture: three inbound trains, four connecting trains, 12 passengers. Independent approach tracks isolate passenger behavior; this is not an MTA station layout. Times are seconds after the test starts.

Not started means the group has not yet gotten off its inbound train. All 12 people remain included at every checkpoint.

| Time | Not started | Walking | Waiting | Boarding | Onboard | Getting off | Completed | Total |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 240 | 7 | 0 | 5 | 0 | 0 | 0 | 0 | 12 |
| 440 | 3 | 0 | 9 | 0 | 0 | 0 | 0 | 12 |
| 640 | 0 | 3 | 6 | 0 | 3 | 0 | 0 | 12 |
| 840 | 0 | 0 | 0 | 0 | 9 | 0 | 3 | 12 |
| 1000 | 0 | 0 | 0 | 0 | 0 | 0 | 12 | 12 |

## Boarding and people left behind

| Time | Event | Train | Group | People |
|---:|---|---|---|---:|
| 240.000 | left_behind | c1 | a/0000 | 5 |
| 240.000 | connection_missed | c1 | a/0000 | 5 |
| 240.000 | connection_missed | c1 | b/0000 | 4 |
| 440.000 | left_behind | c2 | a/0000 | 5 |
| 440.000 | left_behind | c2 | b/0000 | 4 |
| 600.000 | boarding_started | c3 | a/0001 | 3 |
| 640.000 | left_behind | c3 | a/0000 | 2 |
| 640.000 | left_behind | c3 | b/0000 | 4 |
| 640.000 | connection_missed | c3 | c/0000 | 3 |
| 800.000 | boarding_started | c4 | a/0000 | 2 |
| 802.000 | boarding_started | c4 | b/0000 | 4 |
| 806.000 | boarding_started | c4 | c/0000 | 3 |
