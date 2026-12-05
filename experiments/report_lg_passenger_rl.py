"""Paired results for the bounded, physical L-G passenger-reward experiment."""
from pathlib import Path
import json,sys,statistics,hashlib
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import numpy as np
from lg_passenger_rl import waiting_rule,TransferObservation


def report(root):
    rows=json.loads((root/'evaluation.json').read_text())
    assert len(rows)==40
    training=json.loads((root/'training.json').read_text())
    assert len(training)==90
    from apex_dqn import Learner
    restored={f'rl_{seed}':Learner.load(root/f'learner_{seed}.pt',expected_observation_version='transfer_v1')
              for seed in (7,17,27)}
    assert all(l.updates==3000 and l.examples==90 for l in restored.values())
    driver_hash=hashlib.sha256(Path(__file__).with_name('lg_passenger_rl.py').read_bytes()).hexdigest()
    training_groups={}
    for r in training:training_groups.setdefault(json.dumps(r['scenario'],sort_keys=True),[]).append(r)
    fit={}
    for name,learner in restored.items():
        regrets=[]
        for group in training_groups.values():
            assert len(group)==5 and all(r['decision']['observation']==group[0]['decision']['observation'] for r in group)
            action=learner.act({'t':TransferObservation(tuple(group[0]['decision']['observation']))})['t']
            chosen=next(r for r in group if r['decision']['action']==action)
            regrets.append(chosen['decision_cost_person_seconds']-min(r['decision_cost_person_seconds'] for r in group))
        fit[name]=dict(best_choices=sum(r<=1e-3 for r in regrets),cases=len(regrets),
                       mean_minutes_above_best_tested_choice=statistics.mean(regrets)/60,
                       max_minutes_above_best_tested_choice=max(regrets)/60)
    (root/'training_fit.json').write_text(json.dumps(fit,indent=2))
    for r in training+rows:
        d=r['decision'];p=r['passengers']
        assert r['target_departure_s']>=d['time_s']+d['hold_s']-1e-6
        assert p['accounted_passengers']==p['requested_passengers']==p['completed_passengers']
        assert abs(r['reward']+r['decision_cost_person_seconds']/600)<1e-6
        assert abs(r['original_rider_person_seconds']-r['scenario']['aboard_count']*(r['target_destination_s']-d['time_s']))<1e-5
        if r.get('controller')=='wait':
            assert waiting_rule(TransferObservation(tuple(d['observation'])))==d['action']
        if r.get('controller') in restored:
            assert restored[r['controller']].act({'t':TransferObservation(tuple(d['observation']))})['t']==d['action']
        if 'controller' in r:assert r['evaluation_source_sha256']==driver_hash
    training_cases={json.dumps(r['scenario'],sort_keys=True) for r in training}
    assert not training_cases & {json.dumps(r['scenario'],sort_keys=True) for r in rows}
    baseline={r['case']:r for r in rows if r['controller']=='timetable'}
    ready_offsets={};walking_starts={};initial_fleets={}
    for case,b in baseline.items():
        passengers=json.loads((root/f'case_{case}_timetable/passengers.json').read_text())
        group=next(g for g in passengers['groups'] if g['group_id']==b['scenario']['direction'])
        ready_offsets[case]=group['start_s']+group['walk_s']-b['decision']['scheduled_departure_s']
        walking_starts[case]={g['group_id']:g['start_s'] for g in passengers['groups']}
        initial_fleets[case]=json.loads((root/f'case_{case}_timetable/initial_positions.json').read_text())
    paired=[]
    for r in rows:
        b=baseline[r['case']]
        assert r['scenario']==b['scenario']
        assert r['passengers']['unfinished_passengers']==0
        # All policies decide before any action can affect these observations.
        assert r['decision']['observation']==b['decision']['observation']
        folder=root/f'case_{r["case"]}_{r["controller"]}'
        passengers=json.loads((folder/'passengers.json').read_text())
        assert {g['group_id']:g['start_s'] for g in passengers['groups']}==walking_starts[r['case']]
        assert json.loads((folder/'initial_positions.json').read_text())==initial_fleets[r['case']]
        departure=next(e['time_s'] for e in passengers['physical_links']
                       if e['event']=='physical_departure' and e['trip_id']==r['decision']['trip_id'])
        assert departure==r['target_departure_s']
        paired.append(dict(case=r['case'],controller=r['controller'],
            saved_passenger_minutes=(b['decision_cost_person_seconds']-r['decision_cost_person_seconds'])/60,
            extra_original_rider_minutes=(r['original_rider_person_seconds']-b['original_rider_person_seconds'])/60,
            extra_transfer_minutes=(r['transfer_person_seconds']-b['transfer_person_seconds'])/60,
            extra_departure_seconds=r['target_departure_s']-b['target_departure_s'],
            hold_seconds=r['decision']['hold_s'],missed=r['passengers']['missed_connections']))
    for r in paired:
        assert abs(r['saved_passenger_minutes']+r['extra_original_rider_minutes']+r['extra_transfer_minutes'])<1e-5
    frozen=json.loads((root/'frozen/reference_comparison.json').read_text())
    assert frozen['all_exact']
    source_root=Path(__file__).resolve().parents[1]
    sources=list((source_root/'mta_stage1/scripts').glob('*.py'))+[
        Path(__file__),source_root/'experiments/lg_passenger_rl.py',source_root/'experiments/lg_transfer_demo.py']
    (root/'checks.json').write_text(json.dumps(dict(training_outcomes=90,evaluation_runs=40,
        passenger_conservation=True,physical_holds_observed=True,reward_accounting=True,
        training_and_evaluation_cases_disjoint=True,saved_models_reproduce_actions=True,
        current_waiting_rule_reproduces_actions=True,frozen_baseline_exact=True,
        paired_initial_fleets_identical=True,paired_walking_start_times_identical=True,
        validation_source_sha256={str(f.relative_to(source_root)):hashlib.sha256(f.read_bytes()).hexdigest() for f in sources}),indent=2))
    (root/'paired_results.json').write_text(json.dumps(paired,indent=2))
    methods=['timetable','wait','rl_7','rl_17','rl_27']
    names={'timetable':'Timetable departure','wait':'Wait when estimated benefit exceeds cost',
           'rl_7':'RL run 1','rl_17':'RL run 2','rl_27':'RL run 3'}
    aggregate={m:dict(mean_saved_passenger_minutes=statistics.mean(r['saved_passenger_minutes'] for r in paired if r['controller']==m),
                       mean_extra_original_rider_minutes=statistics.mean(r['extra_original_rider_minutes'] for r in paired if r['controller']==m))
               for m in methods}
    rl_mean=statistics.mean(aggregate[m]['mean_saved_passenger_minutes'] for m in methods[2:])
    rule_mean=aggregate['wait']['mean_saved_passenger_minutes']
    (root/'summary.json').write_text(json.dumps(dict(controllers=aggregate,rl_mean_saved_passenger_minutes=rl_mean,
        rule_mean_saved_passenger_minutes=rule_mean,scenarios=8,training_outcomes=90,all_tracked_journeys_completed=True),indent=2))
    conclusion=('The simple waiting rule saved more passenger time than RL in this test.' if rule_mean>rl_mean else
                'RL saved more passenger time than the simple waiting rule in this test.' if rl_mean>rule_mean else
                'RL and the simple waiting rule saved the same average passenger time in this test.')
    text=['# L–G passenger-reward pilot','',
        conclusion+f' Compared with timetable departures, RL saved an average of {rl_mean:.2f} passenger-minutes per case '
        f'across three training runs; the rule saved {rule_mean:.2f}. These are minutes summed across passengers, not minutes per person.','',
        'Each run uses the physical L–G demonstration and the published train timetable. '
        'One receiving train at Lorimer–Metropolitan chooses a hold of 0, 20, 40, 60, or 80 seconds. '
        'All other train decisions use timetable control. Both transfer directions are tested.','',
        'The learner sees approaching and waiting passenger counts, estimated walking time remaining, '
        'people aboard, free places, boarding speed, departure lateness, the next scheduled connection, and receiving service. '
        'Walking durations and counts are supplied assumptions, not measured MTA demand. Before an inbound train arrives, '
        'its published arrival is used; no future actual arrival is exposed. Once a group starts walking, '
        'its remaining walking time is known exactly in this fixed-duration demonstration; prediction errors are not tested.','',
        'The comparison rule uses the same information. It estimates how many passengers can board, '
        'the wait they avoid until the next scheduled train, and the extra time imposed on people aboard. '
        'It holds only when the estimated benefit exceeds that cost. It includes boarding time but conservatively '
        'assumes the departure delay carries through to the next station; it does not know future actual arrivals.','',
        '## Comparison on eight held-out scenarios','',
        'Positive savings mean less total passenger time than leaving on schedule. '
        'Original riders are counted separately through the next station; their ordinary riding time cancels in each paired comparison. '
        'Every tracked passenger completes their journey.','',
        '| Method | Average passenger-minutes saved per case | Average extra minutes for original riders | Average deliberate hold (s) |',
        '|---|---:|---:|---:|']
    for method in methods:
        chosen=[r for r in paired if r['controller']==method]
        text.append(f'| {names[method]} | {statistics.mean(r["saved_passenger_minutes"] for r in chosen):.2f} | '
                    f'{statistics.mean(r["extra_original_rider_minutes"] for r in chosen):.2f} | '
                    f'{statistics.mean(r["hold_seconds"] for r in chosen):.1f} |')
    text+=['','## Decisions by case','',
        'Platform-ready times below use actual train arrivals. Negative times mean the group reached the platform before scheduled departure.','',
        '| Direction | Reached platform, seconds after scheduled departure | Connecting / aboard | Timetable / rule / RL 1 / RL 2 / RL 3 holds (s) |',
        '|---|---:|---:|---|']
    for case,b in baseline.items():
        s=b['scenario'];holds=[next(r['hold_seconds'] for r in paired if r['case']==case and r['controller']==m) for m in methods]
        text.append(f'| {s["direction"]} | {ready_offsets[case]:+.1f} | {s["connecting_count"]} / {s["aboard_count"]} | '+ ' / '.join(map(str,holds))+' |')
    text+=['','## What was trained','',
        'The existing dueling DQN learner with prioritized replay receives 90 complete physical outcomes '
        '(18 training scenarios × five actions), then performs 3,000 updates for each of three independent initializations. '
        'This is offline learning from a small fixed collection. Each episode has one decision, so the target is its measured '
        'passenger-time reward; multi-step returns and Double DQN bootstrapping are not exercised by this pilot. '
        'The eight evaluation combinations are separate from training, and evaluation does not update the model. '
        'They use the same selected timetable connections with different passenger inputs; this does not test new trains or new service periods. '
        'This is not a convergence study or a full distributed APEX experiment.','',
        'On the 18 training scenarios, the models chose a best measured holding action in '
        +', '.join(str(fit[m]['best_choices'])+'/18' for m in methods[2:])
        +' cases respectively. This is a training-fit check, not an additional test result; details are in `training_fit.json`.','',
        'Reward = −(remaining transfer passenger-seconds + original rider count × seconds from the decision to the next station) / 600. '
        'Time already incurred before the decision is excluded. Ten original riders delayed 20 seconds cost 200 passenger-seconds '
        'before any downstream recovery. Boarding already in progress always finishes before departure.','',
        '## Boundaries','',
        'Only the declared transferring groups and original riders on the controlled train are counted. '
        'Original riders are assumed to travel to the next station. Other trains have no declared background passengers, '
        'so these are not whole-network passenger benefits. The full-train cases use an assumed capacity of 100.','',
        'Transfer durations are deliberately constructed to finish near the selected departure. '
        'Walking takes roughly 8–13 minutes in these constructed cases. These long durations are stress inputs, '
        'not measured or typical walking times; the prior demonstration tested 180/270/360 seconds. '
        'The input offsets use published inbound arrivals; actual trains can arrive earlier, so the table and graph use actual platform-ready times.','',
        'The G corridor still uses simplified directional tracks, assumed speeds and station stopping times, '
        'one pre-existing vehicle per trip, and no validated G terminal reuse or shared F operations. '
        'The two-hour overnight timetable is a demonstration, not a rush-hour capacity result.','',
        'Each evaluation folder includes physical movements, station times, passenger events, and safety checks. '
        'Results are paired by scenario; the repeated timetable result is not treated as three independent trials.','',
        '![Passenger time comparison](comparison.png)','']
    if (root/'verification.json').exists():
        verification=json.loads((root/'verification.json').read_text())
        assert verification['pytest']['exit_code']==0 and verification['archive']['ok']
        text+=['## Verification','',
            f'{verification["pytest"]["passed"]} tests passed in the final complete suite. '
            'The fresh 24-hour L-only reproduction matches every compared frozen record exactly. '
            f'All {verification["archive"]["files_verified"]:,} files in the frozen archive verify unchanged. '
            '`checks.json` also verifies saved-model actions, physical departures, matched starting fleets, '
            'matched passenger walking-start times, and the passenger-time arithmetic.','']
    (root/'REPORT.md').write_text('\n'.join(text))
    x=np.arange(8);fig,ax=plt.subplots(figsize=(12,5.5))
    waits=[next(r['saved_passenger_minutes'] for r in paired if r['case']==i and r['controller']=='wait') for i in x]
    rl=np.array([[next(r['saved_passenger_minutes'] for r in paired if r['case']==i and r['controller']==m)
                  for i in x] for m in methods[2:]])
    ax.bar(x-.18,waits,.36,label='Rule: wait when expected benefit exceeds cost',color='#7e9cb5')
    ax.bar(x+.18,rl.mean(axis=0),.36,label='RL average (3 training runs)',color='#2c8c73')
    for index,values in enumerate(rl):ax.scatter(x+.18+(index-1)*.045,values,s=18,color='#173a33',zorder=3)
    ax.axhline(0,color='#444',linewidth=1)
    ax.set_xticks(x,[f'{"L → G" if baseline[i]["scenario"]["direction"]=="L_to_G" else "G → L"}\n'
                      f'{baseline[i]["scenario"]["connecting_count"]} transferring\n{baseline[i]["scenario"]["aboard_count"]} aboard\n'
                      f'ready {ready_offsets[i]:+.1f}s' for i in x],fontsize=8)
    ax.set_xlabel('Ready time is relative to scheduled departure; negative means early')
    ax.set_ylabel('Total minutes saved across passengers')
    ax.set_title('L–G pilot: does waiting help passengers?\nCompared with timetable departures, including people already aboard')
    ax.legend();fig.tight_layout();fig.savefig(root/'comparison.png',dpi=160);plt.close(fig)
    print('\n'.join(text[9:18]))

if __name__=='__main__':report(Path(sys.argv[1]))
