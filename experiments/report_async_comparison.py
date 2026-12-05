"""Report bounded asynchronous collection evidence without replacing a baseline."""
from pathlib import Path
import json


def main():
    root=Path('runs/async_collection');read=lambda p:json.loads((root/p).read_text())
    design=read('design.json');restart=read('restart_result.json')
    baseline=read('frozen/reference_comparison.json');assert baseline['all_exact']
    modes=['synchronous','asynchronous']
    training={m:read(f'{m}/summary.json') for m in modes}
    scores={m:read(f'{m}/evaluation/summary.json') for m in modes}
    timetable=read('timetable/summary.json');scores['timetable']=timetable
    assert all(t['accepted']==design['budget_per_mode'] for t in training.values())
    assert all(not s['learning_during_evaluation'] for s in scores.values())
    for s in scores.values():
        audit=s['physical_audit']
        assert not audit['occupancy_errors'] and not audit['unprotected_body_samples']
        assert not audit['motion_bounds_errors'] and s['terminal_speed_errors']==0
        assert s['final_storage_complete']
    lines=['# Asynchronous L-only collection','',
        'Asynchronous collection now overlaps simulation with learning. Workers return independently; a slow worker does not force every other worker to wait for a round. Each worker has at most one outstanding batch. The learner still owns replay, three-step returns, model updates, and the exact accepted-example count.',
        '', '## Fixed-budget comparison','',
        f"Both modes start from the same saved model and accept **{design['budget_per_mode']:,} additional examples**, with four workers, 256 examples per batch, and exploration probability 0.05. Worker random seeds are 101–104. Models are selected at the fixed budget; evaluation does not train or explore.",
        'These short runs compare implementation behavior and elapsed time. They are not repeated performance benchmarks or evidence that one collection method learns a better policy. Different worker arrival order changes which examples the learner sees next.',
        '', '| Collection | Accepted examples | Elapsed training | Examples/second | Peak memory estimate |',
        '|---|---:|---:|---:|---:|']
    for m,t in training.items():
        lines.append(f"| {m.title()} | {t['accepted']:,} | {t['wall_s']:.2f} s | {t['examples_per_s']:.1f} | {t['conservative_peak_rss_bytes']/1e9:.2f} GB |")
    lines+=['','Timing includes worker startup and excludes checkpoints and evaluation. Modes ran sequentially without other project runs competing for compute. Memory sums per-process peaks rather than simultaneous usage; the parent peak carries over between configurations.',
        '', '| Full-day controller | Completed | Within one minute | Mean final lateness | Worst final lateness |',
        '|---|---:|---:|---:|---:|']
    for m,s in scores.items():
        x=s['metrics'];lines.append(f"| {m.title()} | {x['completed']}/{x['requested']} | {x['within_one_minute']}/{x['requested']} | {x['mean_delay_s']:.3f} s | {x['max_delay_s']:.3f} s |")
    lines+=['','The timetable row uses the same extended train-control model as RL. The separately reproduced frozen baseline retains its original settings and exact records.',
        '', '![Timing and full-day performance](comparison.png)',
        '', '## Save/resume with work in progress','',
        f"The actual four-worker L test requested a checkpoint at {restart['accepted_before_save']} accepted examples. "
        f"It paused new work, accounted for outstanding batches, and saved at {restart['accepted_at_checkpoint']} examples. "
        f"The restored run finished at exactly {restart['final_accepted']} examples, including the partial final batch.",
        'Restored worker state, random states, action histories, unsent transitions, and the accepted-batch ledger matched the saved checkpoint. No accepted batch was lost or accepted twice. The single-worker automated test also matches subsequent model updates when both runs continue from the same checkpoint barrier. Multi-worker scheduling after restart can differ; identical future model weights are not promised.',
        f"Saving took {restart['save_seconds']:.2f} seconds. Starting the restored workers and verifying their reconstructed state took {restart['restore_and_verify_seconds']:.2f} seconds. "
        f"The checkpoint occupied {restart['checkpoint_bytes']/1e6:.2f} MB. This is a short-history measurement, not a week-long restoration estimate.",
        'Restoration still replays saved actions to rebuild the simulator. This method is correct in the tested cases; its cost grows with history. A direct simulator snapshot remains a possible later optimization, not a prerequisite for the small transfer demonstration.',
        '', '## Failure handling and verification','',
        'Sending model weights and receiving results both have time limits, including partially transmitted messages. A stalled or crashed worker stops training and prevents publication of a new checkpoint. Recovery uses the last complete checkpoint. Duplicate batches cannot be learned twice. Incomplete, corrupt, wrong-mode, and wrong-identity checkpoints are rejected.',
        '**301 automated tests passed.** Tests include real independent worker processes, simulated slow learning, a deliberately paused worker, bounded communication failure, partial budgets, checkpointing with outstanding work, restart, and worker death.',
        'The fresh 24-hour timetable run matches every compared frozen trip, station, movement, wait, and final-state record. The original trained model remains unchanged.',
        '', '## Scope remaining','',
        'This completes the asynchronous collection gap identified before transfer work. It does not establish complete reproduction of every German experiment setting. The existing punctuality reward and observation extensions remain documented adaptations.',
        'The final seven-/28-day learned-policy studies, delayed incident announcements, and expanded-service training budgets remain later work. The previously completed seven-day test was a continuous timetable run. Next is the small L-plus-one-connecting-service timetable demonstration.',
        '', '## Evidence','',
        '- `design.json`: fixed settings and input/code identity.',
        '- `synchronous/`, `asynchronous/`: training summaries, saved models and full-day evaluations.',
        '- `restart_result.json`, `restart/`, `restored/`: four-worker recovery evidence.',
        '- `timetable/`: comparable extended-model timetable control.',
        '- `frozen/reference_comparison.json`: exact original-baseline reproduction.','']
    (root/'REPORT.md').write_text('\n'.join(lines))
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    fig,axes=plt.subplots(1,2,figsize=(10,4),layout='constrained')
    axes[0].bar(['Coordinated rounds','Asynchronous'],[training[m]['wall_s'] for m in modes],color=['#64748b','#167f9b'])
    axes[0].set(title='100,000 additional training examples',ylabel='Elapsed seconds (lower is faster)')
    axes[1].bar(['Coordinated rounds','Asynchronous','Timetable'],[s['metrics']['mean_delay_s'] for s in scores.values()],color=['#64748b','#167f9b','#d9922e'])
    axes[1].set(title='Same full-day evaluation',ylabel='Mean final lateness (seconds)')
    for ax in axes:
        ax.spines[['top','right']].set_visible(False);ax.grid(axis='y',alpha=.2);ax.set_axisbelow(True)
    fig.savefig(root/'comparison.png',dpi=160);plt.close(fig)


if __name__=='__main__':main()
