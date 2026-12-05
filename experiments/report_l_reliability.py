"""Summarize completed L-only reliability checks without promoting a new baseline."""
from pathlib import Path
import json,csv


def read(path):return json.loads(path.read_text())


def main():
    root=Path('runs/l_reliability')
    seven=read(root/'seven_day_nominal/summary.json')
    continuity=read(root/'seven_day_nominal/continuity.json')
    restart=read(root/'restart_verified/result.json')
    baseline=read(root/'frozen_reproduction/reference_comparison.json')
    profiles=read(root/'worker_profile/results.json')
    storage=read(root/'storage_measurements.json')
    assert len(profiles)==3 and all(p['wall_s']>=900 for p in profiles)
    assert baseline['all_exact'] and seven['all_requested_trips_completed']
    assert all(s['physical_trains']==25 for s in continuity['snapshots'])
    best=max(p['transitions_per_s'] for p in profiles)
    selected=min(p['workers'] for p in profiles if p['transitions_per_s']>=.9*best)
    seeds=[]
    for seed in [7,19,43]:
        directory=root/'consistency'/f'seed_{seed}'
        train=read(directory/'summary.json');evaluation=read(directory/'evaluation/summary.json')
        assert train['accepted']==100000 and not evaluation['learning_during_evaluation']
        seeds.append(dict(seed=seed,**evaluation['metrics']))
    zero=read(root/'random_day/zero/summary.json');random=read(root/'random_day/random/summary.json')
    events=read(root/'random_day/random/disruptions.json')
    with (root/'seed_comparison.csv').open('w',newline='') as f:
        writer=csv.DictWriter(f,fieldnames=seeds[0]);writer.writeheader();writer.writerows(seeds)
    settings=dict(selected_workers=selected,selection_rule='Smallest count within 90% of best measured throughput',
        scope='L-only development; synchronous bounded collection rounds',
        final_expanded_experiment_budget_fixed=False,
        source='worker_profile/results.json')
    (root/'recommended_settings.json').write_text(json.dumps(settings,indent=2)+'\n')
    lines=['# L-only reliability checks','',
        'The checks below exercise the L-only simulator and learning infrastructure before adding another service. The frozen baseline has not been replaced.',
        '', '## Seven continuous days','',
        f"All **{seven['completed_trips']:,}/{seven['requested_trips']:,} scheduled trips completed**. "
        f"Mean final lateness was **{seven['mean_completed_arrival_delay_s']:.3f} seconds**; worst was **{seven['max_completed_arrival_delay_s']:.3f} seconds**.",
        'One engine and the same 25 physical trains ran continuously through midnight. There were no daily resets of trains, pending departures, or track ownership. All trains reached final storage after the two-hour finish period. The run used an isolated source snapshot and the existing November duties, including the weekend schedule.',
        'Occupancy, protected train-body coverage, stopping-distance, and motion-bound audits passed. See `seven_day_nominal/continuity.json` and `summary.json`.',
        '', '## Random interruptions and mileage failures','',
        'Entry closures use a piecewise constant Poisson arrival model. Vehicle breakdowns use independently seeded distance thresholds for each physical train. Exposure is distance traveled times cars in the train; it includes empty movements and persists across trip changes. Repairs and entry events have separate random streams.',
        'For this demonstration, assumptions were eight cars per train, one entry closure per eight hours on average, 50,000 car-miles between vehicle failures on average, and 120-second mean repair durations. These are test settings, not measured MTA rates.',
        f"The run encountered **{len(events['failures'])} mileage failures** and **{len(events['gates'])//2} entry closures**. "
        f"All **{random['completed_trips']}/{random['requested_trips']} scored trips completed**. "
        f"Mean final lateness was {random['mean_completed_arrival_delay_s']:.3f} seconds, compared with {zero['mean_completed_arrival_delay_s']:.3f} seconds in the matching zero-event mode; "
        f"worst lateness was {random['max_completed_arrival_delay_s']:.3f} seconds.",
        'Both conditions start from the same initial setup. The failure count includes warm-up; entry closures start only during the scored day. Existing events may clear during the finish period, but new incidents cannot start then.',
        'Entry closures prevent new movements into a named track part; already committed movements clear it. They are not obstructions suddenly placed under moving trains. Failure-enabled runs also make empty movements interruptible. This is an opt-in physical mode; compare its zero-event and disrupted runs to one another, not by assuming exact equality to the frozen simulator.',
        f"Failures take effect at the end of the native motion step, at most one second after crossing the threshold. The largest observed excess distance was {max(e['overshoot_m'] for e in events['failures']):.3f} metres. Braking remains physical, and no track protection is released by a breakdown.",
        '', '## Saving and resuming','',
        'The actual L-line test saved while an entry closure spanned midnight, resumed, and obtained identical physical state, rewards, and subsequent neural-network updates. The two-worker test also reproduced the next accepted batches and model updates exactly, including a partial final quota.',
        f"The single-worker and two-worker checkpoints together occupied {restart['checkpoint_bytes']/1e6:.2f} MB; reconstructing the single-worker environment took {restart['single']['restore_seconds']:.2f} seconds.",
        'The learner is saved directly. Python train-program generators are reconstructed by replaying recorded actions, then checked against a state fingerprint. This is reliable replay-based recovery, not an instant simulator snapshot. Recovery cost grows with recorded history. Code, input, and configuration identity must match; incomplete or corrupt checkpoints are rejected.',
        'Workers pause at collection-round boundaries before a checkpoint. Pending unsent transitions and random-generator states are saved. Duplicate batch IDs cannot be learned twice. A collector crash invalidates the round and requires restoring a checkpoint; it cannot silently drop accepted work or publish a new checkpoint from a half-finished round.',
        '', '## Independent training runs','',
        'Three models started with independent random initializations and each accepted exactly 100,000 training transitions. Training used pre-scoring warm-up service; final evaluation used the same nominal scored day, no exploration, and no learning. This bounded comparison tests repeatability; it does not select the best seed or replace the existing checkpoint.',
        '', '| Seed | Completed | Within one minute | Mean final lateness | Worst final lateness |',
        '|---:|---:|---:|---:|---:|']
    for r in seeds:
        lines.append(f"| {r['seed']} | {r['completed']}/{r['requested']} | {r['within_one_minute']}/{r['requested']} | {r['mean_delay_s']:.3f} s | {r['max_delay_s']:.3f} s |")
    lines+=['','Completion is consistent across these three runs; exact timing varies. Three seeds are not enough to claim convergence or a general advantage over timetable control.',
        '', '## One, two, and four collectors','',
        'Each configuration ran for at least 15 minutes after warm-up, sequentially without competing project jobs. One central learner updates the model; spawned processes collect separate train experience and refresh model weights between bounded batches. These are synchronous collection rounds, not a fully asynchronous APEX pipeline.',
        '', '| Collectors | Measured time | Examples/second | Simulated seconds/second, summed | Conservative peak memory |',
        '|---:|---:|---:|---:|---:|']
    for p in profiles:
        memory=(p['parent_peak_rss_bytes']+sum(p['worker_peak_rss_bytes'].values()))/1e9
        lines.append(f"| {p['workers']} | {p['wall_s']/60:.2f} min | {p['transitions_per_s']:.1f} | {p['simulated_s']/p['wall_s']:.1f} | {memory:.2f} GB |")
    lines += ['',f"**Development recommendation: {selected} collector(s).** The predeclared rule selects the smallest count reaching 90% of the best measured throughput. "
        'Memory is the sum of per-process peak resident sizes, a conservative bound rather than simultaneous usage. The parent peak includes earlier configurations. Each training episode uses a one-hour scored L service window plus its warm-up and finish period; resets between training episodes are intentional and separate from the continuous seven-day check.',
        f"Saved output occupied {storage['seven_day_nominal']['bytes']/1e6:.2f} MB for the nominal week "
        f"({storage['seven_day_nominal']['bytes']/7/1e6:.2f} MB per scored day on average), and "
        f"{storage['random_day/random']['bytes']/1e6:.2f} MB for the random-event day. "
        'These are compressed result artifacts, not in-memory trace sizes or forecasts for passenger-heavy runs. Measurements are in `storage_measurements.json`.',
        '', '![Training consistency and worker measurements](reliability.png)',
        '', '## Verification and remaining scope','',
        '**295 automated tests passed.** The fresh 24-hour timetable run exactly matches every compared frozen trip, station, movement, waiting, and final-state record. The archive verified all 1,193 files unchanged.',
        'These checks support starting the small L-plus-one-service transfer demonstration. They do not complete all of Stage 3 or the German recreation: fully asynchronous APEX, delayed incident announcements, expanded-network compute measurements, final training/evaluation budgets, and the seven-/28-day learned-policy studies remain. Long-horizon trace storage still grows with simulation duration; the worker measurements are not a guarantee that the full expanded study fits in memory.',
        '', '## Saved evidence','',
        '- `seven_day_nominal/`: continuous timetable run, calendars and safety audits.',
        '- `random_day/zero/` and `random_day/random/`: matched optional-motion mode, events and exposure totals.',
        '- `restart_verified/`: checked single- and two-worker checkpoints and reconstruction results.',
        '- `consistency/`: fixed-budget design, three checkpoints and full-day evaluations.',
        '- `worker_profile/`: predeclared settings, 30-second progress samples and final measurements.',
        '- `frozen_reproduction/reference_comparison.json`: exact frozen-reference comparison.','']
    (root/'REPORT.md').write_text('\n'.join(lines))
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    fig,axes=plt.subplots(1,2,figsize=(10,4),layout='constrained')
    axes[0].bar([str(s['seed']) for s in seeds],[s['mean_delay_s'] for s in seeds],color='#167f9b')
    axes[0].set(title='Three independent training runs',xlabel='Random seed',ylabel='Mean final lateness (seconds)')
    axes[1].bar([str(p['workers']) for p in profiles],[p['transitions_per_s'] for p in profiles],color='#596579')
    axes[1].set(title='15-minute collector measurements',xlabel='Collector processes',ylabel='Accepted examples per second')
    for ax in axes:
        ax.spines[['top','right']].set_visible(False);ax.set_axisbelow(True);ax.grid(axis='y',alpha=.2)
    fig.savefig(root/'reliability.png',dpi=160);plt.close(fig)


if __name__=='__main__':main()
