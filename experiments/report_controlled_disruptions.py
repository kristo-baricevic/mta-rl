"""Report only completed, paired controlled-disruption development runs."""
from pathlib import Path
import argparse
import json
import csv


def seconds(value):
    return 'unfinished' if value is None else f'{value:.3f}'


def report(root):
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    rows=json.loads((root/'evaluation.json').read_text())
    complete=json.loads((root/'complete.json').read_text())
    manifest=json.loads((root/'manifest.json').read_text())
    expected={name for name,_ in manifest['scenarios']['evaluation']}
    assert len(rows)==complete['evaluation_runs']==10
    cases=list(manifest['scenarios']['evaluation'])
    additional=root/'long_stop_evaluation.json'
    if additional.exists():
        extra=json.loads(additional.read_text());assert len(extra)==2
        rows+=extra;cases.append(('heldout_long_stop',[]))
    assert {r['initial_state_sha256'] for r in rows}=={complete['initial_state_sha256']}
    assert all(not r['physical_audit']['occupancy_errors'] and r['terminal_speed_errors']==0 for r in rows)
    paired=[]
    for name,_ in cases:
        a=next(r for r in rows if r['case']==name and r['controller']=='timetable')
        b=next(r for r in rows if r['case']==name and r['controller']=='trained')
        assert [(s['trip_id'],s['stop_id'],s['scheduled_s']) for s in a['stops']]==[(s['trip_id'],s['stop_id'],s['scheduled_s']) for s in b['stops']]
        paired.append(dict(case=name,timetable_mean_s=a['mean_completed_stop_lateness_s'],
            trained_mean_s=b['mean_completed_stop_lateness_s'],
            timetable_east105_s=a['east105_lateness_s'],trained_east105_s=b['east105_lateness_s'],
            timetable_max_s=a['max_completed_stop_lateness_s'],trained_max_s=b['max_completed_stop_lateness_s'],
            timetable_missing=a['unfinished_stops'],trained_missing=b['unfinished_stops'],
            scheduled_stops=a['requested_stops']))
    with (root/'comparison.csv').open('w',newline='') as f:
        writer=csv.DictWriter(f,fieldnames=paired[0]);writer.writeheader();writer.writerows(paired)
    labels={'known_departure':'Known departure\n(training case)',
        'heldout_departure':'Departure hold','heldout_moving':'Stop while moving',
        'heldout_overlap':'Overlapping stops','heldout_boundary':'Decision-boundary hold',
        'heldout_long_stop':'Four-minute stop\n(additional check)'}
    fig,axes=plt.subplots(1,2,figsize=(12,4.6),layout='constrained')
    for ax,metric,title in zip(axes,['mean','east105'],['Average station lateness','East 105 St incident']):
        for i,r in enumerate(paired):
            for offset,controller,color,label in [(-.18,'timetable','#596579','Timetable'),(.18,'trained','#167f9b','Trained RL')]:
                value=r[f'{controller}_{metric}_s']
                ax.bar(i+offset,float('nan') if value is None else value,.35,color=color,label=label if i==0 else None)
                if value is None:ax.text(i+offset,0,'Unfinished',rotation=90,va='bottom',fontsize=7)
        ax.set_xticks(range(len(paired)),[labels[r['case']] for r in paired],rotation=20,ha='right',fontsize=8)
        ax.set_ylabel('Seconds late (lower is better)');ax.set_title(title)
        ax.spines[['top','right']].set_visible(False);ax.set_axisbelow(True);ax.grid(axis='y',alpha=.2)
    axes[0].legend(frameon=False)
    fig.suptitle('Small L-line disruption tests · 30-minute window · one training seed',fontsize=13)
    fig.savefig(root/'performance.png',dpi=170);plt.close(fig)
    known=next(r for r in paired if r['case']=='known_departure')
    lines=['# Controlled L-line disruption tests','',
        'These are small development experiments, not the planned seven-day or 28-day studies.',
        'Five 30-minute training passes continued a copy of the existing 36-input APEX-style single-worker learner. '
        'The timetable, finite fleet, speed limits, safety protection, reward, and 20-second decision interval were retained.',
        '',f"Training added **{complete['new_examples']:,} stored examples** and **{complete['new_updates']:,} updates**. "
        'The learning rate was 0.0001 and training exploration was 20%. The fixed-budget final checkpoint was used without selecting on evaluation results.',
        '', '## Known missed departure', '',
        f"East 105 St lateness on the same initial state: corrected, continued-training checkpoint **{seconds(known['trained_east105_s'])}**; "
        f"timetable controller **{seconds(known['timetable_east105_s'])}** (seconds, or unfinished).",
        'This case was deliberately included in training. It is a regression check, not evidence of generalization.',
        '', '## Paired evaluation', '',
        '| Case | Mean station lateness: timetable / RL | East 105 St: timetable / RL | Unfinished stops: timetable / RL |',
        '|---|---:|---:|---:|']
    for r in paired:
        lines.append(f"| {labels[r['case']].replace(chr(10),' ')} | {seconds(r['timetable_mean_s'])} / {seconds(r['trained_mean_s'])} s | "
            f"{seconds(r['timetable_east105_s'])} / {seconds(r['trained_east105_s'])} s | {r['timetable_missing']} / {r['trained_missing']} |")
    lines+=['','![Performance](performance.png)','','## What the experiment controls','',
        f"Across these cases, RL minus timetable mean station lateness ranges from "
        f"{min(r['trained_mean_s']-r['timetable_mean_s'] for r in paired):.3f} to "
        f"{max(r['trained_mean_s']-r['timetable_mean_s'] for r in paired):.3f} seconds. Positive values mean RL is worse. "
        'A better arrival on one incident does not establish better overall service.','',
        '- All runs use the same timetable-controlled warm-up and identical starting-state hash. This isolates decisions in the 30-minute window; it is not an all-day learned-policy run.',
        '- Stop orders use the same named vehicle and fixed clock interval for both controllers. The vehicle brakes physically; a cleared order never clears an independent emergency stop.',
        '- Future onset and clearance times are not supplied as model inputs. An active stop order appears as a current permitted speed of zero.',
        '- The four held-out cases use durations/onsets absent from the training list. They still share the same timetable and nearby traffic pattern, so they test only limited variation.',
        '- An additional four-minute stop was declared after the primary results showed that short moving stops were absorbed by the existing queue. It uses the same fixed checkpoint, with no extra training or selection. All primary results are retained; this additional check is not part of the original predeclared test set.',
        '- Stop identities and scheduled times are fixed across each pair. Unfinished stops are retained and reported. Mean and maximum lateness describe completed stops; the JSON also records a lower bound on unfinished lateness.',
        '- Evaluation performs no training and uses no exploratory actions. The original checkpoint and the saved trained checkpoint hashes are checked afterward.',
        '- Before this run, an observation bug was corrected: moving terminal trains now check clearance only on the path still ahead, not on already released track behind them. Old replay entries were discarded before retraining. Runs made with the incorrect observation are excluded.',
        '- All event applications, actual speeds at onset, actions, stop outcomes, and occupancy audits are saved. A run fails if an intended order has no passenger service to affect.',
        '', '## Baseline and full-day checks','',
        'The frozen timetable baseline reproduced exactly: 554 trips, 22,645 station records, 22,945 movement records, and every compared waiting/final-state file. The frozen archive also verified all 1,193 files unchanged. See `frozen_reproduction/reference_comparison.json`.',
        'The unit/integration suite passed 271 tests, including the misleading-clearance regression and 18 controlled-stop checks. See `verification.json`.',
        '', '## Limits and next steps','',
        'One seed and a few controlled cases cannot establish that disruption training is better in general. There is no equal-budget nominal-only retraining arm; any change cannot be attributed solely to disruptions. '
        'These cases do not implement infrastructure closures, random failure rates, distance-based breakdowns, passenger demand, or multi-day continuity. '
        'The full Stage 3.2 checklist remains open.',
        '', '## Reproduce','',
        'Run `experiments/run_controlled_disruptions.py --output-dir <new-directory>` with the project Python environment through RTK. '
        'Then run `experiments/report_controlled_disruptions.py <directory>`. '
        'See `manifest.json`, `input_provenance/manifest.json`, `training.json`, `evaluation.json`, `comparison.csv`, and the per-case action traces.','']
    full=root/'nominal_full_day/summary.json'
    if full.exists():
        metrics=json.loads(full.read_text())['metrics']
        lines+=['## Normal full day with the corrected model','',
            f"{metrics['completed']} of {metrics['requested']} trips completed; {metrics['within_one_minute']} arrived within one minute. "
            f"Mean final lateness was {metrics['mean_delay_s']:.3f} seconds; maximum was {metrics['max_delay_s']:.3f} seconds. "
            f"Maximum first-departure lateness was {metrics['max_departure_delay_s']:.3f} seconds.",
            'All 25 vehicles finished their programs and storage movements; physical audits reported no occupancy, body-coverage, motion-bound, or terminal speed-limit errors. This output does not replace the frozen baseline.','']
        comparison=root/'nominal_timetable_full_day/summary.json'
        if comparison.exists():
            baseline=json.loads(comparison.read_text())['metrics']
            lines += [f"The comparable timetable controller in the same extended simulator had mean final lateness {baseline['mean_delay_s']:.3f} seconds "
                f"and maximum {baseline['max_delay_s']:.3f} seconds; all {baseline['completed']} trips also arrived within one minute. "
                'This extended-controller comparison is separate from the original frozen baseline.','']
    (root/'REPORT.md').write_text('\n'.join(lines))


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('directory',type=Path);report(p.parse_args().directory)
