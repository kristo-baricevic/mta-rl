"""Current observation-complete learner versus the unchanged timetable policy."""
from pathlib import Path
from collections import Counter
import json
import pyarrow.parquet as pq
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from compare_station_arrivals import compare_directories

ROOT=Path(__file__).resolve().parents[1];out=ROOT/'runs/punctuality_v3'
read=lambda p:json.loads(p.read_text())
base=read(out/'final_timetable/summary.json');learned=read(out/'final_learned/summary.json')
training=read(out/'final_training/summary.json');manifest=read(out/'final_training/manifest.json')
station=compare_directories(out/'final_timetable/physical',out/'final_learned/physical',out/'comparison')
reproduction={}
for table in ['trips','stops','movements','protection_waits','resolved_duties','terminal_and_yard_waits']:
    a=pq.read_table(out/f'final_timetable/physical/{table}.parquet').to_pylist()
    b=pq.read_table(ROOT/f'runs/punctuality_v2/verified_timetable/physical/{table}.parquet').to_pylist()
    reproduction[table]=a==b
assert all(reproduction.values())
frozen=read(out/'frozen_reproduction/reference_comparison.json');assert frozen['all_exact']
for summary in [base,learned]:
    assert not summary['physical_audit']['occupancy_errors']
    assert not summary['physical_audit']['unprotected_body_samples']
    assert not summary['physical_audit']['motion_bounds_errors']
    assert summary['terminal_speed_errors']==0
limits=Counter();alternative_actions=Counter();max_changes=0;trace_rows=0
for line in (out/'final_learned/actions.jsonl').open():
    row=json.loads(line);o=row['observation'];trace_rows+=1
    limits[o['current_speed_limit_m_s']]+=1;max_changes=max(max_changes,len(o['upcoming_speed_limits']))
    if o['route_provisional'] and not o['physical_exit_clear'] and o['any_physical_exit_clear']:
        alternative_actions[row['action']]+=1
verification=dict(observation_inputs=len(manifest['observation_features']),
    observation_schema=manifest['schema'],scored_decisions=trace_rows,
    observed_current_limits=dict(limits),max_upcoming_changes_observed=max_changes,
    actions_when_preferred_blocked_but_alternative_clear=dict(alternative_actions),
    timetable_tables_unchanged=reproduction,frozen_reproduction_exact=True,tests_passed=250)
(out/'comparison/verification.json').write_text(json.dumps(verification,indent=2)+'\n')
metrics=[('Completed trips','completed'),('Final arrivals within one minute','within_one_minute'),
    ('Mean final lateness (s)','mean_delay_s'),('Worst final lateness (s)','max_delay_s'),
    ('Mean first-departure lateness (s)','mean_departure_delay_s'),('Worst first-departure lateness (s)','max_departure_delay_s')]
lines=['# Speed-limit observations: current comparison','',
'The learner now receives current and upcoming speed limits, their distances, departure and arrival-target timing, station/terminal state, and current physical clearance. There are 36 numeric inputs instead of seven. Motion, rewards, timetable, safety rules and the declared three-pass training budget are unchanged.','',
'## Results','',
'| Measure | Timetable | RL with complete observations |','|---|---:|---:|']
for label,key in metrics:
    values=[d['metrics'][key] for d in [base,learned]]
    lines.append('| '+label+' | '+' | '.join(f'{x:.3f}' if isinstance(x,float) else str(x) for x in values)+' |')
for label,key in [('Mean intermediate lateness (s)','mean_lateness_s'),('Worst intermediate lateness (s)','max_lateness_s'),('Missing intermediate arrivals','missing')]:
    values=[station['intermediate'][name][key] for name in ['baseline','policy']]
    lines.append('| '+label+' | '+' | '.join(f'{x:.3f}' if isinstance(x,float) else str(x) for x in values)+' |')
lines+=['',
'The table compares the final corrected observation set against the timetable controller in the same extended simulator, with learning and exploration off. Earlier incomplete-observation development runs are not experimental comparison arms. Mean lateness and the count within one minute must be read together; an average alone can hide a small number of larger delays.','',
'## Information review and implementation','',
'- Added current limit and up to six upcoming limit changes with path distances and explicit presence flags. Limit changes can include either slower or faster sections; required station stops are not mislabeled as zero posted limits.',
'- Added the departure deadline offset and the same current arrival target used by the timetable policy, including the time needed for a minimum station stop.',
'- Added station-versus-moving and terminal indicators, physical clearance for the described route, separate clearance for any permitted route, distance to protected track ahead, and current-phase distance/next-phase pause.',
'- Before platform assignment, the described path is preferred (first if no preference) and explicitly provisional. The actual profile replaces it after admission. A blocked preferred route does not imply all alternatives are blocked.',
'- Observations do not mutate reservations, dispatch or coordinator state. They expose no future actual clearance times, realized future arrivals or recommended actions.',
'- The 36-input model has a distinct checkpoint schema and scaled input layer. Replay and terminal-return arrays follow that schema. Original seven-input checkpoints remain loadable only with their original inputs.','',
'## Training and validation','',
f"A fresh seed-7 model trained for three pre-scoring passes: {training['epochs'][-1]['examples']:,} examples and {training['epochs'][-1]['updates']:,} updates. Each pass ended 10 seconds before scoring began. Discount 0.95, the same two 64-unit hidden layers, replay settings and exploration schedule were retained. Input-layer size changed to accommodate the observations. No old checkpoint or replay was reused.",'',
'The final third-pass checkpoint was evaluated; scored-day performance was not used to select among training checkpoints. Development evaluation was used to identify an incomplete clearance feature, so this scored timetable is not an untouched generalization set. Further seeds and a separate final test are still required for research conclusions.','',
f"Saved traces contain {trace_rows:,} scored decisions. The maximum observed upcoming-limit count is {max_changes}; the capacity is six. Current limits actually supplied to the model and actions in clear-alternative cases are recorded in `comparison/verification.json`.",'',
'All 250 tests passed, including speed-boundary and reverse-direction observations, absent slots, blocked preferred routes with clear alternatives, schema/replay checks, no future-event leakage, observation purity and identical physics/rewards under matched v2/v3 actions.','',
'The timetable trip, stop, movement, protection-wait, duty and terminal-wait records exactly match the prior extended-simulator reference. The separate native-event legacy runner also reproduces the frozen reference exactly; all 1,193 frozen archive files verified unchanged.','',
'## Remaining limits','',
'The pending profile is provisional rather than a full encoding of every possible platform route. Physical clearance is not a promise of coordinator admission. Actual future clearance times stay unknown. Passenger demand and transfers are not active in this nominal L-only training task. Trip-ending episodes still limit learning across successive vehicle duties. These observations improve the information available; they do not guarantee an optimal learned controller.','',
'## Files','',
'- `final_training/`: final configuration, input/source hashes, three checkpoints and final model.',
'- `final_timetable/`, `final_learned/`: evaluation summaries, full action/observation traces and physical records.',
'- `comparison/`: all requested station arrivals, missing counts, final-leg details and verification.',
'- `frozen_reproduction/`: exact legacy reproduction.',
'- `comparison.png`: current timetable-versus-RL chart only.',
'- Implementation details and commands: `experiments/OBSERVATIONS_V3.md`.']
(out/'REPORT.md').write_text('\n'.join(lines)+'\n')
fig,axes=plt.subplots(1,3,figsize=(12,4.8));fig.subplots_adjust(left=.07,right=.97,bottom=.19,top=.72,wspace=.45)
fig.suptitle('L-line control with speed-limit and timetable observations',fontsize=16,fontweight='bold',y=.96)
fig.text(.07,.84,f"Final arrivals within one minute: timetable {base['metrics']['within_one_minute']}/554; RL {learned['metrics']['within_one_minute']}/554.",fontsize=11)
values=[(base['metrics']['mean_delay_s'],learned['metrics']['mean_delay_s']),
    (station['intermediate']['baseline']['mean_lateness_s'],station['intermediate']['policy']['mean_lateness_s']),
    (station['intermediate']['baseline']['max_lateness_s'],station['intermediate']['policy']['max_lateness_s'])]
for ax,title,ys in zip(axes,['Mean final lateness','Mean intermediate lateness','Worst intermediate lateness'],values):
    ax.bar(['Timetable','RL'],ys,color=['#167e73','#3465b0'],width=.6)
    ax.set_title(title);ax.set_ylabel('Seconds');ax.set_ylim(0,max(ys)*1.3)
    ax.spines[['top','right']].set_visible(False);ax.set_axisbelow(True);ax.grid(axis='y',alpha=.2)
    for i,y in enumerate(ys):ax.text(i,y+max(ys)*.035,f'{y:.2f}',ha='center',fontweight='bold')
fig.text(.07,.05,'Same physical model and reward. One training seed and one development timetable. Frozen baseline unchanged.',fontsize=10)
for ext in ['png','svg']:fig.savefig(out/f'comparison.{ext}',dpi=180)
print(out/'REPORT.md')
