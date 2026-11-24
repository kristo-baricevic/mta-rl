# Simple passenger transfer examples

Synthetic times and capacities, not measured MTA operations. All groups leave the inbound train at 10:00 and walk for two minutes.

Boarding and alighting take one second per person. A committed group finishes boarding even if departure is requested meanwhile. New groups cannot start boarding after that request.

## Successful walk

1 people; 1 catch the intended train; 0 miss it. 0 remain on the platform at its departure. All 1 finish their journey by the end of this example.

| Time | What happens | Details |
|---|---|---|
| 10:00:00.0 | walking started | portion_id=people/0000, count=1, completion_s=120 |
| 10:02:00.0 | platform reached | portion_id=people/0000, count=1 |
| 10:04:59.0 | train arrived | trip_id=intended |
| 10:04:59.0 | boarding started | portion_id=people/0000, count=1, trip_id=intended, completion_s=300.0 |
| 10:05:00.0 | departure requested | trip_id=intended |
| 10:05:00.0 | boarding finished | portion_id=people/0000, count=1, trip_id=intended |
| 10:05:00.0 | train departed | trip_id=intended, load=1 |
| 10:09:00.0 | train arrived | trip_id=next |
| 10:10:00.0 | departure requested | trip_id=next |
| 10:10:00.0 | train departed | trip_id=next, load=0 |
| 10:10:01.0 | journey completed | portion_id=people/0000, count=1, trip_id=intended |

## Missed connection

1 people; 0 catch the intended train; 1 miss it. 0 remain on the platform at its departure. All 1 finish their journey by the end of this example.

| Time | What happens | Details |
|---|---|---|
| 10:00:00.0 | walking started | portion_id=people/0000, count=1, completion_s=120 |
| 10:00:50.0 | train arrived | trip_id=intended |
| 10:01:00.0 | departure requested | trip_id=intended |
| 10:01:00.0 | connection missed | portion_id=people/0000, count=1, trip_id=intended, reason=walking_not_complete |
| 10:01:00.0 | train departed | trip_id=intended, load=0 |
| 10:02:00.0 | platform reached | portion_id=people/0000, count=1 |
| 10:09:00.0 | train arrived | trip_id=next |
| 10:09:00.0 | boarding started | portion_id=people/0000, count=1, trip_id=next, completion_s=541.0 |
| 10:09:01.0 | boarding finished | portion_id=people/0000, count=1, trip_id=next |
| 10:10:00.0 | departure requested | trip_id=next |
| 10:10:00.0 | train departed | trip_id=next, load=1 |
| 10:15:01.0 | journey completed | portion_id=people/0000, count=1, trip_id=next |

## Two spaces five people

5 people; 2 catch the intended train; 3 miss it. 3 remain on the platform at its departure. All 5 finish their journey by the end of this example.

| Time | What happens | Details |
|---|---|---|
| 10:00:00.0 | walking started | portion_id=people/0000, count=5, completion_s=120 |
| 10:02:00.0 | platform reached | portion_id=people/0000, count=5 |
| 10:04:00.0 | train arrived | trip_id=intended |
| 10:04:00.0 | group split | root_id=people, boarding_count=2, remaining_count=3 |
| 10:04:00.0 | boarding started | portion_id=people/0001, count=2, trip_id=intended, completion_s=242.0 |
| 10:04:02.0 | boarding finished | portion_id=people/0001, count=2, trip_id=intended |
| 10:05:00.0 | departure requested | trip_id=intended |
| 10:05:00.0 | connection missed | portion_id=people/0000, count=3, trip_id=intended, reason=capacity |
| 10:05:00.0 | train departed | trip_id=intended, load=2 |
| 10:09:00.0 | train arrived | trip_id=next |
| 10:09:00.0 | boarding started | portion_id=people/0000, count=3, trip_id=next, completion_s=543.0 |
| 10:09:03.0 | boarding finished | portion_id=people/0000, count=3, trip_id=next |
| 10:10:00.0 | departure requested | trip_id=next |
| 10:10:00.0 | train departed | trip_id=next, load=3 |
| 10:10:02.0 | journey completed | portion_id=people/0001, count=2, trip_id=intended |
| 10:15:03.0 | journey completed | portion_id=people/0000, count=3, trip_id=next |

## Full train

5 people; 0 catch the intended train; 5 miss it. 5 remain on the platform at its departure. All 5 finish their journey by the end of this example.

| Time | What happens | Details |
|---|---|---|
| 10:00:00.0 | walking started | portion_id=people/0000, count=5, completion_s=120 |
| 10:02:00.0 | platform reached | portion_id=people/0000, count=5 |
| 10:04:00.0 | train arrived | trip_id=intended |
| 10:05:00.0 | departure requested | trip_id=intended |
| 10:05:00.0 | connection missed | portion_id=people/0000, count=5, trip_id=intended, reason=capacity |
| 10:05:00.0 | train departed | trip_id=intended, load=2 |
| 10:09:00.0 | train arrived | trip_id=next |
| 10:09:00.0 | boarding started | portion_id=people/0000, count=5, trip_id=next, completion_s=545.0 |
| 10:09:05.0 | boarding finished | portion_id=people/0000, count=5, trip_id=next |
| 10:10:00.0 | departure requested | trip_id=next |
| 10:10:00.0 | train departed | trip_id=next, load=5 |
| 10:15:05.0 | journey completed | portion_id=people/0000, count=5, trip_id=next |
