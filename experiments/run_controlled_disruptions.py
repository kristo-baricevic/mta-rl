"""Bounded L-line training/evaluation with declared deterministic stop orders."""
from pathlib import Path
import argparse
import hashlib
import json
import time
from dataclasses import asdict
import sys
from concurrent.futures import ProcessPoolExecutor
import multiprocessing

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'mta_stage1/scripts'))
from run_punctuality_v2 import environment,timetable_actions
from controlled_disruptions import StopOrder,ControlledStops
from apex_dqn import Learner,Replay,ThreeStep
from rl_environment import collect

TARGET=1794841920.
START=TARGET-290
END=TARGET+1510
TRIP='2026-11-16|BFA26GEN-L054-Weekday-00_057700_L..S21R'
LEADER='2026-11-16|BFA26GEN-L054-Weekday-00_057450_L..S21R'
SOURCE=ROOT/'runs/punctuality_v3/final_training/learner.pt'


def scenarios():
    # These cases are fixed before running training. No held-out case selects
    # the checkpoint, budget, reward, architecture, or hyperparameters.
    return dict(
        training=[('known_departure',[]),
                  ('departure_hold',[('L007',55,85)]),
                  ('moving_stop',[('L012',-105,-45)]),
                  ('overlap',[('L012',-105,-65),('L012',-85,-25)]),
                  ('known_departure_repeat',[])],
        evaluation=[('known_departure',[]),
                    ('heldout_departure',[('L007',58,108)]),
                    ('heldout_moving',[('L012',-101,-11)]),
                    ('heldout_overlap',[('L012',-101,-41),('L012',-61,19)]),
                    ('heldout_boundary',[('L007',50,110)])])


def dump(path,data):path.write_text(json.dumps(data,indent=2,allow_nan=False)+'\n')
def digest(path):return hashlib.sha256(path.read_bytes()).hexdigest()


def prepare(name,orders):
    env=environment(version='punctuality_v3');obs=env.reset();last=time.monotonic()
    while env.sim.engine.now<START:
        obs=env.step(timetable_actions(env,obs)).observations
        if time.monotonic()-last>25:
            print(json.dumps(dict(case=name,phase='common warmup',seconds_remaining=START-env.sim.engine.now)),flush=True)
            last=time.monotonic()
    e=env.sim.engine
    assert e.now==START
    initial=dict(positions=sorted(e.positions.items()),
        pending=sorted((v,t.label,t.earliest) for v,(t,_) in e.pending.items()),
        rolling=sorted((v,s['task'].label,s['x'],s['speed']) for v,s in e.rolling.states.items()),
        terminal=sorted((v,s['task'].label,s['phase'],s['x'],s['speed']) for v,s in e.service_motion.states.items()),
        owners=sorted((r,v) for r,v in e.p.owner.items()))
    initial_hash=hashlib.sha256(json.dumps(initial,sort_keys=True).encode()).hexdigest()
    env.sim.cutoff=END
    ControlledStops(e,[StopOrder(f'{name}_{i}',v,TARGET+a,TARGET+b) for i,(v,a,b) in enumerate(orders)])
    return env,initial_hash


def result(env,initial_hash):
    actual={(r['instance_id'],r['stop_id']):r['arrival_s'] for r in env.sim.stops}
    stops=[]
    for trip,duty in env.duties.items():
        for stop in env.expected(trip):
            scheduled=duty['service_epoch_utc_s']+stop['arrival_s']
            if not START<=scheduled<END:continue
            arrived=actual.get((trip,stop['stop_id']))
            stops.append(dict(trip_id=trip,stop_id=stop['stop_id'],scheduled_s=scheduled,
                actual_s=arrived,lateness_s=None if arrived is None else max(0.,arrived-scheduled),
                unfinished_lateness_lower_bound_s=max(0.,END-scheduled) if arrived is None else 0.))
    completed=[r['lateness_s'] for r in stops if r['actual_s'] is not None]
    e=env.sim.engine;audit=e.audit()
    assert not audit['occupancy_errors']
    assert e.service_motion.speed_errors==0
    assert e.rolling.minimum_slack>=-1e-4
    assert all(r['status']=='applied' for r in e.controlled_stops.history),e.controlled_stops.history
    target=next(r for r in stops if r['trip_id']==TRIP and r['stop_id']=='L28S')
    departure=next((m['motion_start_s'] for m in e.moves if m['label']==f'service:{LEADER}:22'),None)
    return dict(initial_state_sha256=initial_hash,window_start_s=START,window_end_s=END,
        requested_stops=len(stops),completed_stops=len(completed),unfinished_stops=len(stops)-len(completed),
        mean_completed_stop_lateness_s=sum(completed)/len(completed) if completed else None,
        max_completed_stop_lateness_s=max(completed) if completed else None,
        total_lateness_including_unfinished_lower_bound_s=sum(completed)+sum(r['unfinished_lateness_lower_bound_s'] for r in stops),
        east105_lateness_s=target['lateness_s'],leader_departure_s=departure,
        physical_audit=audit,minimum_stopping_slack_m=e.rolling.minimum_slack,
        terminal_speed_errors=e.service_motion.speed_errors,events=e.controlled_stops.history,
        movements=[m for m in e.moves if m['start_s']>=START],
        stops=stops)


def evaluate_case(args):
    name,orders,mode,checkpoint,out,common_hash=args
    env,initial_hash=prepare(name,orders);assert initial_hash==common_hash
    policy=None if mode=='timetable' else Learner.load(checkpoint,expected_observation_version='punctuality_v3')
    before=(policy.updates,policy.examples) if policy else None
    if policy:policy.online.eval();policy.online.requires_grad_(False)
    case_dir=out/f'{name}_{mode}';case_dir.mkdir();obs=env.observe()
    with (case_dir/'actions.jsonl').open('w') as trace:
        while not env.done:
            actions=policy.act(obs,0) if policy else timetable_actions(env,obs)
            for trip,o in obs.items():
                e=env.sim.engine
                blockers=[]
                if o.vehicle_id in e.pending:
                    blockers=[sorted({e.p.owner[r] for route in routes for r in route.resources
                        if r in e.p.owner and e.p.owner[r]!=o.vehicle_id}) for routes in e.pending_routes[o.vehicle_id]]
                trace.write(json.dumps(dict(trip_id=trip,action=actions[trip],
                    observation=asdict(o),pending_path_blockers=blockers))+'\n')
            obs=env.step(actions).observations
    if policy:assert before==(policy.updates,policy.examples)
    row=dict(case=name,controller=mode,learning_during_evaluation=False,**result(env,initial_hash))
    dump(case_dir/'summary.json',row)
    print(json.dumps({k:row[k] for k in ('case','controller','east105_lateness_s','mean_completed_stop_lateness_s','unfinished_stops')}),flush=True)
    return row


def run(out):
    out.mkdir(parents=True,exist_ok=False)
    declared=scenarios();source_hash=digest(SOURCE)
    sources=[Path(__file__)]+[ROOT/'mta_stage1/scripts'/name for name in (
        'controlled_disruptions.py','physical_core.py','rolling_motion.py','terminal_control.py',
        'planning_observations.py','rl_environment.py','apex_dqn.py','run_physical_baseline.py')]
    dump(out/'manifest.json',dict(scenarios=declared,source_checkpoint=str(SOURCE),source_sha256=source_hash,
        window_start_s=START,window_end_s=END,seed=7,training_passes=5,
        learning_rate=.0001,exploration=.2,updates_per_transitions=4,
        evaluation_exploration=0,checkpoint_selection='last fixed-budget checkpoint',
        known_case_is_training_data=True,heldout_timings_are_development_tests=True,
        observation_fix='Ignore released resources behind a moving terminal train',
        old_replay_discarded=True,evaluation_processes=2,
        source_sha256s={str(p.relative_to(ROOT)):digest(p) for p in sources}))
    learner=Learner.load(SOURCE,expected_observation_version='punctuality_v3')
    # Retain learned weights, but never mix old, incorrect clearance observations
    # into training after correcting the observation bug.
    learner.replay=Replay(learner.config.capacity,learner.config.alpha)
    learner.returns=ThreeStep(learner.config.gamma,observation_version='punctuality_v3')
    learner.config.learning_rate=.0001
    for group in learner.optimizer.param_groups:group['lr']=.0001
    start_examples=learner.examples;start_updates=learner.updates;transitions=0
    training=[];common_hash=None
    for index,(name,orders) in enumerate(declared['training']):
        env,initial_hash=prepare(name,orders)
        if common_hash is None:common_hash=initial_hash
        assert common_hash==initial_hash
        reward=0.
        for row in collect(env,lambda obs:learner.act(obs,.2)):
            learner.add(row);transitions+=1;reward+=row['reward']
            if transitions%4==0:learner.train()
        learner.flush()
        training.append(dict(case=name,reward=reward,examples=learner.examples-start_examples,
            updates=learner.updates-start_updates,**result(env,initial_hash)))
        dump(out/'training.json',training)
        print(json.dumps(dict(phase='training',case=name,examples=learner.examples-start_examples,
            east105_lateness_s=training[-1]['east105_lateness_s'])),flush=True)
    learner.save(out/'learner.pt');trained_hash=digest(out/'learner.pt')
    dump(out/'summary.json',dict(control_version='punctuality_v3',training_budget_passes=5,
        training_window_seconds=1800,new_examples=learner.examples-start_examples,
        new_updates=learner.updates-start_updates,evaluation_used_for_selection=False))
    evaluation=[]
    jobs=[(name,orders,mode,out/'learner.pt',out,common_hash)
        for name,orders in declared['evaluation'] for mode in ('timetable','trained')]
    with ProcessPoolExecutor(max_workers=2,mp_context=multiprocessing.get_context('spawn')) as pool:
        for row in pool.map(evaluate_case,jobs):
            evaluation.append(row)
            dump(out/'evaluation.json',evaluation)
    assert digest(SOURCE)==source_hash and digest(out/'learner.pt')==trained_hash
    dump(out/'complete.json',dict(source_unchanged=True,trained_checkpoint_sha256=trained_hash,
        new_examples=learner.examples-start_examples,new_updates=learner.updates-start_updates,
        training_cases=len(training),evaluation_runs=len(evaluation),initial_state_sha256=common_hash))


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--output-dir',type=Path,required=True)
    run(parser.parse_args().output_dir)
