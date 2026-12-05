"""Report frozen policy evaluation separately from training progress."""
from pathlib import Path
import json
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt

ROOT=Path(__file__).resolve().parents[1]
out=ROOT/'runs/dqn_full_day_evaluation'
learned=json.loads((out/'comparison.json').read_text())
control=json.loads((ROOT/'runs/dqn_full_day_maximum_speed_control/comparison.json').read_text())
cases=[('Timetable',learned['timetable_metrics']),('20-second\nmax-speed control',control['trained_policy_metrics']),('Learned DQN',learned['trained_policy_metrics'])]
colors=['#167e73','#c78936','#3465b0']
fig,axes=plt.subplots(1,2,figsize=(11,5.3))
fig.patch.set_facecolor('#f7f9fc')
fig.subplots_adjust(left=.09,right=.97,bottom=.25,top=.77,wspace=.32)
fig.suptitle('Full-day L-line evaluation: punctuality',fontsize=19,fontweight='bold',y=.96)
fig.text(.09,.865,'Saved model, no exploration or learning. Same 554 requested trips.',fontsize=11)
values=[[100*m['within_one_minute']/m['requested'] for _,m in cases],[m['mean_delay_s'] for _,m in cases]]
for ax,ys,title,label in zip(axes,values,['Arrivals within one minute','Average final-arrival lateness'],['Percent of requested trips','Seconds late']):
    ax.bar(range(3),ys,color=colors,width=.6)
    ax.set_xticks(range(3),[name for name,_ in cases]);ax.set_title(title,fontweight='bold',pad=12);ax.set_ylabel(label)
    ax.set_ylim(0,max(ys)*1.22);ax.spines[['top','right']].set_visible(False)
    ax.set_axisbelow(True);ax.grid(axis='y',alpha=.18)
    for i,v in enumerate(ys):ax.text(i,v+max(ys)*.025,f'{v:.1f}'+('%' if ax is axes[0] else ' s'),ha='center',fontsize=11,fontweight='bold')
fig.text(.09,.08,'All three runs completed every requested trip. The 20-second control helps separate\ndecision timing from the learned policy. This is one deterministic timetable, not a broad evaluation.',fontsize=10,linespacing=1.5)
for suffix in ['png','svg']:fig.savefig(out/f'performance.{suffix}',dpi=180)

lines=['# Full-day frozen DQN evaluation','',
       'The saved learner was run without exploration or optimizer updates. Its weights and checkpoint were verified unchanged. Every run uses the same 554 requested trips, fleet, timetable inputs, physical protection, warmup, and two-hour drain. The original timetable controller retains its native timing; the additional maximum-speed control uses the same 20-second RL interface as the learned model.','',
       '| Measure | Timetable | 20-second maximum-speed control | Learned DQN |',
       '|---|---:|---:|---:|']
for label,key in [('Trips completed','completed'),('Final arrivals within 30 seconds','within_30_seconds'),('Final arrivals within one minute','within_one_minute'),('Final arrivals within five minutes','within_five_minutes'),('Mean final lateness, seconds','mean_delay_s'),('Worst final lateness, seconds','max_delay_s'),('Mean first-departure lateness, seconds','mean_departure_delay_s')]:
    lines.append('| '+label+' | '+' | '.join(f'{m[key]:.2f}' if isinstance(m[key],float) else str(m[key]) for _,m in cases)+' |')
lines+=['','All trips completed, so the delay summaries include all 554 requested trips.','',
        'The learned policy requested the stop action 5,524 times during scored-trip decision intervals (7.96% of those actions). These counts include pending departures as well as moving mainline trains; they do not isolate the causal effect of each stop request.','',
        '| Rolling mainline stopped time, summed across trains | Train-hours |','|---|---:|']
for name,seconds in [('Timetable',learned['rolling_stopped_train_seconds']['timetable']),('20-second maximum-speed control',control['rolling_stopped_train_seconds']['policy']),('Learned DQN',learned['rolling_stopped_train_seconds']['policy'])]:
    lines.append(f'| {name} | {seconds/3600:.2f} |')
lines+=['','Stopped time includes warmup and drain and excludes ordinary station/yard waiting. It is summed over all trains, not the length of one train’s wait.','',
        'The learned run completed final storage and had no occupancy, body-coverage, or motion-bound violations. Stopping-distance checks passed within floating-point tolerance. The frozen baseline archive verified unchanged for all 1,193 files.','',
        'These results do not justify replacing the timetable controller. The original training run covered only part of warmup; evaluation now covers the full scored day. Next work should examine the learned stop-action values and train/evaluate further under the same fixed protocol. Do not change the frozen baseline to accommodate the learner.','',
        f'Checkpoint SHA-256: `{learned["checkpoint_sha256"]}`.','',
        'Evidence: `comparison.json`, `progress.json`, `physical/`, and `performance.png` in this directory. The matched control is in `../dqn_full_day_maximum_speed_control/`.','',
        'Reproduce with `experiments/evaluate_l_dqn.py`, using a new `--output-dir`; add `--mode maximum_speed` for the timing-matched control.']
(out/'REPORT.md').write_text('\n'.join(lines)+'\n')
print(out/'REPORT.md')
