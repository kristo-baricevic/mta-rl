"""Explain identical final scores using the corrected model and frozen baseline only."""
from pathlib import Path
from collections import defaultdict,Counter
import csv,json,hashlib
import pyarrow.parquet as pq
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt

ROOT=Path(__file__).resolve().parents[1];out=ROOT/'runs/dqn_action_audit'
repeat=out/'repeated_evaluation';previous=ROOT/'runs/dqn_coverage_gamma95_evaluation'
read=lambda p:json.loads(p.read_text())
summary=read(repeat/'station_comparison.json');audit=read(repeat/'motion_audit.json')
assert read(repeat/'comparison.json')==read(previous/'comparison.json')
for name in ['trips','stops','movements']:
    assert pq.read_table(repeat/f'physical/{name}.parquet').to_pylist()==pq.read_table(previous/f'physical/{name}.parquet').to_pylist()
locked=defaultdict(set)
for line in (repeat/'actions.jsonl').open():
    row=json.loads(line)
    if row['remaining_stops']==1:locked[row['trip_id']].add(row['locked'])
rows=list(csv.DictReader((repeat/'station_arrivals.csv').open()))
largest=max(rows,key=lambda r:float(r['policy_minus_baseline_s']))
example=[r for r in rows if r['instance_id']==largest['instance_id']]
example.sort(key=lambda r:float(r['scheduled_arrival_s']))
names={r['stop_id']:r['stop_name'] for r in pq.read_table(ROOT/'mta_stage1/data/stops.parquet').to_pylist()}
fig,ax=plt.subplots(figsize=(13,6.5));fig.subplots_adjust(bottom=.37,top=.82,left=.07,right=.98)
for model,label,color in [('baseline','Timetable baseline','#167e73'),('policy','Corrected RL model','#3465b0')]:
    ax.plot(range(len(example)),[float(r[f'{model}_signed_error_s']) for r in example],label=label,color=color,marker='o',markersize=4)
ax.axhline(0,color='#777777',linestyle='--',linewidth=1)
ax.set_xticks(range(len(example)),[names[r['stop_id']] for r in example],rotation=55,ha='right',fontsize=9)
ax.set_ylabel('Seconds relative to scheduled arrival\n(positive = late; negative = early)')
ax.legend();ax.grid(axis='y',alpha=.2);ax.spines[['top','right']].set_visible(False)
fig.suptitle('Different journeys, the same final arrival',fontsize=19,fontweight='bold',y=.96)
fig.text(.07,.89,'One real-timetable trip: the RL train reaches Bedford Av 81.6 seconds after the baseline, then catches up.',fontsize=11)
fig.text(.07,.025,'Example selected for the largest station-arrival difference; it is not an average across trips.',fontsize=10)
for ext in ['png','svg']:fig.savefig(out/f'station_example.{ext}',dpi=170)
evidence=dict(repeated_evaluation_exact_match=True,
    repeated_tables_exact_match=['trips','stops','movements'],
    scored_physical_steps_checked=sum(audit['physical_steps_by_action'].values()),
    speed_cap_mismatches=audit['cap_or_dynamic_control_violations'],
    trips_with_only_locked_final_approach=sum(v=={True} for v in locked.values()),
    trips_with_controllable_final_approach=sum(v=={False} for v in locked.values()),
    example_trip=largest['instance_id'],largest_station_difference_s=float(largest['policy_minus_baseline_s']),
    final_legs=summary['final_leg'])
(out/'verification.json').write_text(json.dumps(evidence,indent=2)+'\n')
text=f'''# Why final-arrival scores match

The corrected RL model controls mainline speeds, but it does not independently control the entire train operation. Both versions use the same scheduled-departure floor, minimum station stop, protection rules, and automatic terminal movements. These shared rules can erase earlier timing differences before the final stop. The previous final-only comparison concealed this.

## Requested actions reach physical motion

We repeated the full evaluation with read-only instrumentation immediately before and after each mainline motion step. Across {evidence['scored_physical_steps_checked']:,} scored-trip steps, every applied speed cap matched the selected model action; there were zero mismatches or missing dynamic-control flags. Actual speeds still obey acceleration, braking, station stopping, and train spacing. A stop command therefore brakes a moving train rather than instantly freezing it.

Three short control checks started from an identical real L-line state, changed one train's requested speed for 60 seconds, then resumed maximum speed. Half speed delayed the next station arrival by 30 seconds. Stop caused braking followed by no movement and delayed arrival by 65 seconds. These are integration checks, not experimental policies or training results. See `action_probes.json`.

The repeated learned evaluation reproduced every saved trip, station, and movement record from the corrected model's earlier run. Its checkpoint and weights stayed unchanged. Instrumentation did not alter the results.

## Why the endpoints converge

- Stations do not permit departure before the scheduled time. An earlier arrival often means more time waiting at the next station, not an earlier next departure. Modest delays can also be absorbed by time available later in the schedule.
- Of 554 trips, 542 have final approaches that allow only continuing the prescribed movement. Their terminal speed is not chosen by RL. The other 12 final approaches are controllable mainline movements.
- The two controllers begin their final legs at the same time on 552 trips. Final-leg duration matches on 539; actual final-arrival time matches on 537.
- The remaining 17 final arrivals differ, but both versions arrive early on each of those trips. Reporting lateness as `max(0, actual - scheduled)` gives zero in both cases. Thus all 554 final-lateness values match even though only 537 final-arrival timestamps match.

This is shared timetable and terminal logic, not copied baseline results. The terminal restriction is an explicit limitation of the existing RL interface. We have not changed it or the physical simulator in this investigation.

## Intermediate station comparison

| Measure | Frozen timetable | Corrected RL |
|---|---:|---:|
| Expected intermediate arrivals | 11,955 | 11,955 |
| Missing intermediate arrivals | 0 | 0 |
| Mean intermediate lateness | 0.031 s | 1.360 s |
| Intermediate arrivals more than one minute late | 2 | 2 |
| Mean signed arrival error (negative means early) | -21.13 s | -28.37 s |

Only 664 intermediate arrival timestamps match. RL arrives earlier at 8,621 and later at 2,670. It tends to arrive earlier overall but has more accumulated positive lateness; these are different measures. The largest difference is 81.64 seconds later than the baseline at Bedford Av. On that trip, the difference diminishes along the line and both versions reach Canarsie at exactly the same time. `station_example.png` shows its actual timing relative to the schedule.

## Fix and limits

Every future DQN evaluation now writes `station_comparison.json` and `station_arrivals.csv`, including intermediate and final arrivals, signed errors, positive lateness, and missing stops. Missing arrivals remain in the expected total. Optional `--audit-motion` checks requested versus applied speed caps. Regression tests cover intermediate delays hidden by matching final arrivals and rejection of duplicate stop records.

No learner, reward, training setting, physical rule, timetable, or frozen baseline was changed. There is no evidence of a broken action connection to fix. The issue corrected here is incomplete evaluation and the overstated interpretation of matching endpoint scores. This comparison does not establish RL improvement over the timetable controller. It also does not test independent learned terminal control, passenger outcomes, or generalization to new scenarios.

Full repository test run: 230 passed. The original frozen archive verified unchanged for all 1,193 files. Existing unrelated working-tree edits were preserved.

## Reproduction

Use the project Python environment and RTK wrapper:

```sh
rtk proxy python experiments/probe_l_actions.py --output NEW_PROBE.json
rtk proxy python experiments/evaluate_l_dqn.py --checkpoint runs/dqn_coverage_gamma95/learner.pt --output-dir NEW_EVALUATION --audit-motion --trace-actions
```

Read-only artifacts: `repeated_evaluation/motion_audit.json`, `repeated_evaluation/station_comparison.json`, `repeated_evaluation/station_arrivals.csv`, `repeated_evaluation/final_legs.json`, and `verification.json`. Only the frozen timetable and corrected model appear in this comparison; failed development runs are excluded.
'''
# Verify the explanation about the 17 differing endpoint times directly.
final_rows=[]
for trip in locked:
    stops=[r for r in rows if r['instance_id']==trip]
    final_rows.append(max(stops,key=lambda r:float(r['scheduled_arrival_s'])))
different=[r for r in final_rows if abs(float(r['policy_minus_baseline_s']))>1e-6]
assert len(different)==17
assert all(float(r['policy_signed_error_s'])<=0 and float(r['baseline_signed_error_s'])<=0 for r in different)
(out/'REPORT.md').write_text(text)
print(json.dumps(evidence,indent=2))
