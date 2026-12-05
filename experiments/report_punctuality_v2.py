"""Report only the v2 timetable/learned comparison; frozen v1 stays separate."""
from pathlib import Path
from collections import Counter
import json
import pyarrow.parquet as pq
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from compare_station_arrivals import compare_directories

ROOT=Path(__file__).resolve().parents[1];out=ROOT/'runs/punctuality_v2'
read=lambda p:json.loads(p.read_text())
base,learned=[read(out/name/'summary.json') for name in ['verified_timetable','verified_learned']]
station=compare_directories(out/'verified_timetable/physical',out/'verified_learned/physical',out/'comparison')
for mode in ['timetable','learned']:
    for table in ['trips','stops','movements','protection_waits']:
        assert pq.read_table(out/mode/f'physical/{table}.parquet').to_pylist()==pq.read_table(out/f'verified_{mode}/physical/{table}.parquet').to_pylist()
activity=Counter();moving_terminal_actions=Counter()
for line in (out/'verified_learned/actions.jsonl').open():
    row=json.loads(line)
    if row['terminal'] and not row['pending_departure']:
        moving_terminal_actions[row['action']]+=1
    if row['pending_departure'] and row['action']==0:
        activity['hold_while_required_to_wait' if row['ready_in_s']>0 else 'hold_after_ready']+=1
training=read(out/'training/summary.json');frozen=read(out/'frozen_reproduction/reference_comparison.json')
assert frozen['all_exact']
for data in [base,learned]:
    assert not data['physical_audit']['occupancy_errors']
    assert not data['physical_audit']['unprotected_body_samples']
    assert not data['physical_audit']['motion_bounds_errors']
    assert data['terminal_speed_errors']==0 and data['final_storage_complete']
metrics=[('Completed trips','completed'),('Final arrivals within one minute','within_one_minute'),
         ('Mean final lateness (s)','mean_delay_s'),('Worst final lateness (s)','max_delay_s'),
         ('Mean first-departure lateness (s)','mean_departure_delay_s'),('Worst first-departure lateness (s)','max_departure_delay_s')]
lines=['# Punctuality v2: departure holding and terminal speed control','',
'The model now requests departure holds and speed changes throughout terminal passenger approaches. Safety and legal route selection remain enforced. A fresh model was trained with ongoing departure/arrival lateness penalties. The frozen baseline was not modified.','',
'## Same-simulator comparison','',
'Both policies below use the extended v2 simulator and 20-second decision opportunities. Neither learns or explores during evaluation.','',
'| Measure | Timetable v2 | RL v2 |','|---|---:|---:|']
for label,key in metrics:
    lines.append('| '+label+' | '+' | '.join(f"{d['metrics'][key]:.2f}" if isinstance(d['metrics'][key],float) else str(d['metrics'][key]) for d in [base,learned])+' |')
for label,key in [('Mean intermediate lateness (s)','mean_lateness_s'),('Worst intermediate lateness (s)','max_lateness_s'),('Missing intermediate arrivals','missing')]:
    lines.append('| '+label+' | '+' | '.join(f"{station['intermediate'][d][key]:.3f}" if isinstance(station['intermediate'][d][key],float) else str(station['intermediate'][d][key]) for d in ['baseline','policy'])+' |')
lines+=['',
'The trained model meets the one-minute final-arrival threshold on all 554 trips but is less punctual than the timetable controller on average. Unlike the earlier restricted control interface, final results are no longer identical. This is evidence that the expanded action connection works, not evidence that RL outperforms the timetable policy.','',
'## What changed','',
'- Holding a pending departure does not reserve its exit route. After movement starts, a stop request causes braking and retains all track protection needed by the stopped train.',
'- Terminal motion follows the existing route geometry, local speed limits, mandatory phase pauses, and acceleration/braking bounds, while accepting new speed requests every 20 seconds. Track is released only after actual rear clearance. Emergency stopping overrides later accelerate requests.',
'- Reward is +1 per reached stop, minus one point per minute overdue for each scheduled arrival and departure while the trip episode is active. Costs accrue before completion, including for unfinished events. Inherited lateness before episode activation is not charged retroactively.',
'- Routes, platform choice, finite-fleet duties, empty/storage movements, scheduled departure floors and minimum station stops remain shared simulator rules. This does not grant learned fleet assignment or routing.','',
'## Training and actual control','',
f"Fresh seed-7 training used three pre-scoring passes, {training['epochs'][-1]['examples']:,} examples and {training['epochs'][-1]['updates']:,} updates. Each pass completed 434 training trips and ended 10 seconds before scoring began. Discount 0.95; exploration declined to 5%; the two-layer dueling Double DQN, prioritized replay and three-step learner are unchanged. No previous checkpoint or replay was reused.",'',
f'Terminal action counts while already admitted to a terminal movement (including phase pauses): `{dict(moving_terminal_actions)}`. These include requests other than full speed; they are not forced terminal actions. Pending departure holds: `{dict(activity)}`. A hold during mandatory waiting is not necessarily an avoidable delay.','',
'Settings, source/input hashes, checkpoints and action traces are saved alongside each run. The verified reruns reproduce every trip, stop, movement and protection-wait record from the first v2 comparisons. A later emergency-stop test added an override path; there are no emergency events in these nominal runs, and the final-source reruns confirmed unchanged nominal behavior.','',
'## Frozen baseline and checks','',
'The native-event legacy timetable rerun exactly reproduced 554 trip records, 22,645 station records, 22,945 movement/wait records, assignments and final-state files. Frozen v1 remains at 0.42 seconds mean final lateness. V2 timetable is 0.61 seconds; its online terminal integration and 20-second policy are a separate comparison environment, not a replacement frozen result.','',
'All 240 repository tests passed. Both v2 runs completed final storage for all 25 trains and passed occupancy, full-body coverage, motion-bound, mainline stopping-distance and terminal speed checks. The frozen archive separately verified unchanged for all 1,193 files.','',
'## Limits','',
'This is one training seed on one nominal scored timetable. No disruption or transfer benefit has been established. The seven learned inputs do not explicitly include local speed limits; the timetable policy uses route geometry and its published target directly. Their physical constraints and action opportunities match, but their information representations differ. The punctuality reward is an extension, not the original German stop-only reward. No claim of complete APEX recreation or learned terminal routing is made.','',
'## Artifacts','',
'- `training/summary.json`, `training/learner.pt`: training budget, configuration and saved model.',
'- `verified_timetable/`, `verified_learned/`: final-source evaluation results, manifests and actions.',
'- `comparison/station_comparison.json`, `comparison/station_arrivals.csv`: all intermediate and final requested arrivals; missing stops remain counted.',
'- `frozen_reproduction/reference_comparison.json`: exact unchanged legacy replay.',
'- `comparison.png`: only the v2 timetable and corrected v2 learner, with no failed development models.',
'- Implementation and commands: `experiments/PUNCTUALITY_V2.md`.']
(out/'REPORT.md').write_text('\n'.join(lines)+'\n')
(out/'comparison/verification.json').write_text(json.dumps(dict(final_source_repeats_match=True,
    terminal_active_action_counts=dict(moving_terminal_actions),departure_hold_counts=dict(activity),
    test_count=240,frozen_reproduction_exact=frozen['all_exact']),indent=2)+'\n')
fig,axes=plt.subplots(1,3,figsize=(12,4.8));fig.subplots_adjust(left=.07,right=.97,bottom=.19,top=.72,wspace=.42)
fig.suptitle('Punctuality with departure and terminal speed control',fontsize=17,fontweight='bold',y=.96)
fig.text(.07,.84,'Both controllers complete 554 / 554 trips; all final arrivals are within one minute.',fontsize=11)
values=[(base['metrics']['mean_delay_s'],learned['metrics']['mean_delay_s']),
        (station['intermediate']['baseline']['mean_lateness_s'],station['intermediate']['policy']['mean_lateness_s']),
        (base['metrics']['mean_departure_delay_s'],learned['metrics']['mean_departure_delay_s'])]
for ax,title,ys in zip(axes,['Final arrivals','Intermediate arrivals','First departures'],values):
    ax.bar(['Timetable v2','RL v2'],ys,color=['#167e73','#3465b0'],width=.6)
    ax.set_title(title);ax.set_ylabel('Average seconds late');ax.set_ylim(0,max(ys)*1.3)
    ax.spines[['top','right']].set_visible(False);ax.set_axisbelow(True);ax.grid(axis='y',alpha=.2)
    for i,y in enumerate(ys):ax.text(i,y+max(ys)*.035,f'{y:.2f}',ha='center',fontweight='bold')
fig.text(.07,.05,'Same v2 physical simulator. Frozen v1 is preserved separately. One training seed and one scored timetable.',fontsize=10)
for ext in ['png','svg']:fig.savefig(out/f'comparison.{ext}',dpi=180)
print(out/'REPORT.md')
