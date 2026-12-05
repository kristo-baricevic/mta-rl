"""Preserve the unsuccessful tail-delay tradeoff as well as the final improvement."""
from pathlib import Path
import json,collections,hashlib
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt

ROOT=Path(__file__).resolve().parents[1];runs=ROOT/'runs'
out=runs/'dqn_training_revision';out.mkdir(exist_ok=True)
paths=['dqn_full_day_evaluation','dqn_coverage_v1_evaluation','dqn_coverage_gamma95_evaluation']
results=[json.loads((runs/name/'comparison.json').read_text()) for name in paths]
metrics=[results[0]['timetable_metrics']]+[r['trained_policy_metrics'] for r in results]
labels=['Timetable','Original DQN','Longer training\noriginal\ndiscount','Longer training\nadjusted\ndiscount']
colors=['#167e73','#b94c4c','#c78936','#3465b0']
fig,axes=plt.subplots(1,2,figsize=(12,5.7))
fig.patch.set_facecolor('#f7f9fc');fig.subplots_adjust(left=.08,right=.97,bottom=.27,top=.78,wspace=.3)
fig.suptitle('DQN investigation: before and after training changes',fontsize=19,fontweight='bold',y=.96)
fig.text(.08,.88,'Same 554 requested trips. No exploration, learning, or baseline changes during evaluation.',fontsize=11)
values=[[100*m['within_one_minute']/m['requested'] for m in metrics],[m['mean_delay_s'] for m in metrics]]
for ax,ys,title,ylabel in zip(axes,values,['Final arrivals within one minute','Average final-arrival lateness'],['Percent of requested trips','Seconds late']):
    ax.bar(range(4),ys,color=colors,width=.65);ax.set_xticks(range(4),labels,fontsize=9)
    ax.set_title(title,fontweight='bold');ax.set_ylabel(ylabel);ax.set_ylim(0,max(ys)*1.22)
    ax.spines[['top','right']].set_visible(False);ax.set_axisbelow(True);ax.grid(axis='y',alpha=.18)
    for i,value in enumerate(ys):ax.text(i,value+max(ys)*.025,f'{value:.1f}'+('%' if ax is axes[0] else ' s'),ha='center',fontsize=10,fontweight='bold')
fig.text(.08,.10,'Longer training alone improved the average but worsened the longest delay to 17 minutes.\nThe adjusted model matches final-arrival lateness, but still has 23 late first departures and more stopped time.',fontsize=10,linespacing=1.6)
for ext in ['png','svg']:fig.savefig(out/f'comparison.{ext}',dpi=180)

categories={}
for name in ['dqn_coverage_v1_trace','dqn_coverage_gamma95_evaluation']:
    counts=collections.Counter();gaps=[]
    for line in (runs/name/'actions.jsonl').open():
        row=json.loads(line)
        if row['action']!=0:continue
        counts['mandatory_wait' if row['ready_in_s']>0 else 'moving' if row['speed']>0 else 'stationary_ready']+=1
        if row['ready_in_s']==0 and row['next_stop_lateness_s']>0:
            counts['stop_while_next_arrival_already_late']+=1;gaps.append(row['q'][0]-row['q'][4])
    categories[name]=dict(counts=counts,mean_late_stop_margin=sum(gaps)/len(gaps) if gaps else None)
(out/'diagnosis.json').write_text(json.dumps(categories,indent=2)+'\n')
lines=['# DQN stop/slow investigation and training revision','',
'## Findings','',
'No reward-counting, Double DQN target, or physical-control bug was established. The evidence instead showed an inadequately trained value function and weak separation between action values. On 10,000 saved original replay states, 1,386 allowed-action predictions exceeded the maximum remaining +1-per-stop reward. Some trains selected stop over maximum speed by only a few hundredths of a reward point. These are learned-value errors, not rewards actually received.','',
'The original run trained on only 11.11 hours of the setup/warmup timetable (10,495 examples, 2,607 updates). More complete pre-scoring coverage improved most final arrivals, but a trace exposed persistent late departures and a severe delay cascade. L009 waited 830.04 seconds for its `putin_16_east105` yard movement; later trips on the same vehicle inherited the delay. Its first badly delayed passenger trip was already late when its learning episode began and was predominantly choosing maximum speed. This is why blaming only that trip’s own speed choices would be misleading. The exact resource owner causing the yard wait was not recovered from the saved trace.','',
'Stop-action counts alone were also misleading: many stop choices occur during mandatory station waiting. The trace now records observations and all five action values, so those cases can be separated from stopping while already late.','',
'## Controlled changes','',
'1. Train through the complete available pre-scoring period (ending 10 seconds before the scored day), retaining the original reward, discount 0.99, replay, network, optimizer, and exploration settings. This produced 57,429 examples and 14,341 updates.','',
'2. Repeat the same coverage with only the reward discount changed from 0.99 to 0.95. This puts more weight on reaching nearby stops sooner and increases the distinction between getting a reward now and after several decisions. It changes the learning objective’s time preference, not the +1 stop reward or physical simulator. This run produced 57,386 examples and 14,330 updates.','',
'The baseline, timetable, finite fleet, action choices, route permissions, and speed/protection assumptions were unchanged. No action was hard-coded to maximum speed, no stop action was removed, and no lateness penalty or imitation-learning target was added. Original checkpoints and evaluations are retained.','',
'## Full-day results','',
'| Measure | Timetable | Original DQN | More coverage, discount 0.99 | More coverage, discount 0.95 |',
'|---|---:|---:|---:|---:|']
for label,key in [('Completed trips','completed'),('Final arrivals within one minute','within_one_minute'),('Mean final lateness (seconds)','mean_delay_s'),('Worst final lateness (seconds)','max_delay_s'),('Mean first-departure lateness (seconds)','mean_departure_delay_s'),('Worst first-departure lateness (seconds)','max_departure_delay_s')]:
    lines.append('| '+label+' | '+' | '.join(f'{m[key]:.2f}' if isinstance(m[key],float) else str(m[key]) for m in metrics)+' |')
lines+=['',
'All four cases completed all 554 trips. The adjusted model matched each individual trip’s final lateness, not merely the aggregate average. Actual arrival timestamps matched for 537 trips; the other 17 differed while still having the same reported lateness.','',
'The intermediate coverage-only model made 5,423 stop choices when the next arrival was already late and mandatory departure waiting had ended; the adjusted model made 11. This is a direct action-trace comparison. It does not prove every such stop was avoidable: other trains can still constrain movement.','',
'## Remaining differences','',
'The adjusted policy has 23 late first departures, with mean 1.19 seconds and maximum 50 seconds across all trips. The timetable baseline has none. Summed rolling-mainline stopped time is 18.04 train-hours versus 4.24 for the baseline (and 39.32 for the original DQN). These totals include warmup and drain, exclude ordinary station/yard waiting, and are summed across trains. More coverage alone increased this total to 131.56 train-hours. Thus matching final-arrival punctuality does not make the controllers equivalent.','',
'On the same saved replay probes, values exceeding the remaining-stop bound fell from 1,386 to 265 after coverage-only training and to 197 with the adjusted discount. Approximation errors remain.','',
'Both revised models completed final storage and passed occupancy, body-coverage, motion-bound, and stopping-distance checks. All 213 existing tests passed. The frozen archive verified unchanged for all 1,193 files.','',
'This is a development comparison on one deterministic timetable, used to guide tuning. It is not an independent generalization test or proof of real-world safety. Training did not advance into the scored day, but evaluation has been reused to make development decisions. Additional scenarios and training seeds remain necessary before selecting a research result.','',
'## Files','',
'- Training: `../dqn_coverage_v1/` and `../dqn_coverage_gamma95/` (settings, input/source hashes, checkpoint).',
'- Evaluations: `../dqn_coverage_v1_evaluation/` and `../dqn_coverage_gamma95_evaluation/`.',
'- Action traces: `../dqn_coverage_v1_trace/actions.jsonl` and `../dqn_coverage_gamma95_evaluation/actions.jsonl`.',
'- Paired final-arrival and departure checks: `../dqn_coverage_gamma95_evaluation/paired_diagnosis.json`.',
'- Graph: `comparison.png`; stop-category summary: `diagnosis.json`.','',
'Reproduce using `experiments/train_dqn_coverage.py --output-dir NEW_DIR --epochs 1 --gamma .95`, then `experiments/evaluate_l_dqn.py --checkpoint NEW_DIR/learner.pt --output-dir NEW_EVAL_DIR --trace-actions`. Use the project Python environment and RTK wrapper.']
(out/'REPORT.md').write_text('\n'.join(lines)+'\n')
print(out/'REPORT.md')
