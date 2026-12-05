"""Versioned training/comparison with departure holds and terminal speed control."""
from pathlib import Path
from dataclasses import asdict
from collections import Counter
import argparse,json,sys,time,hashlib
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'mta_stage1/scripts'))
from apex_dqn import Learner,Config,observation_spec
from rl_environment import TimedRLEnvironment,collect,SPEEDS
from run_physical_baseline import LBaseline
from physical_core import Motion
from summarize_punctuality import summarize
from train_single_worker_dqn import record_manifest
from compare_station_arrivals import compare_directories

VERSION='punctuality_v2'
def environment(hours=24,version=VERSION):
    return TimedRLEnvironment(lambda:LBaseline('calibrated_service',hours),control_version=version)

def manifest(out,version=VERSION):
    out.mkdir(parents=True,exist_ok=False);record_manifest(out)
    p=out/'manifest.json';data=json.loads(p.read_text());data['control_version']=version
    for source in [Path(__file__),ROOT/'mta_stage1/scripts/terminal_control.py',ROOT/'experiments/compare_station_arrivals.py']:
        data['sha256'][str(source.relative_to(ROOT))]=hashlib.sha256(source.read_bytes()).hexdigest()
    if version=='punctuality_v3':
        source=ROOT/'mta_stage1/scripts/planning_observations.py'
        data['sha256'][str(source.relative_to(ROOT))]=hashlib.sha256(source.read_bytes()).hexdigest()
    features,scales,schema=observation_spec(version if version=='punctuality_v3' else 'legacy')
    data.update(schema=schema,observation_features=features,observation_scales=scales.tolist())
    data['reward']='+1 per stop minus summed overdue departure/arrival seconds divided by 60; charged continuously'
    p.write_text(json.dumps(data,indent=2)+'\n')

def train(out,epochs,version=VERSION):
    manifest(out,version);learner=Learner(Config(seed=7,gamma=.95,
        observation_version=version if version=='punctuality_v3' else 'legacy'));curve=[];count=0;last=time.monotonic()
    for epoch in range(epochs):
        env=environment(1,version);env.reset();ticks=int((env.sim.start-env.sim.engine.now)//20)
        total=completed=0
        def policy(obs):return learner.act(obs,max(.05,1-learner.examples/30000))
        for transition in collect(env,policy,max_steps=ticks):
            learner.add(transition);count+=1;total+=transition['reward'];completed+=transition['terminated']
            if count%4==0:learner.train()
            if time.monotonic()-last>25:
                print(json.dumps(dict(mode='train',epoch=epoch+1,examples=learner.examples,
                    completed=completed,hours_before_scoring=(env.sim.start-env.sim.engine.now)/3600)),flush=True);last=time.monotonic()
        learner.flush();learner.save(out/f'epoch_{epoch+1}.pt')
        assert env.sim.engine.now<env.sim.start
        assert not env.sim.engine.audit()['occupancy_errors']
        assert env.sim.engine.service_motion.speed_errors==0
        curve.append(dict(epoch=epoch+1,examples=learner.examples,updates=learner.updates,
            reward=total,reached_stops=len(env.reward_events),completed_trips=completed,
            overdue_penalty=env.punctuality_penalty,training_end_s=env.sim.engine.now,
            scoring_start_s=env.sim.start,terminal_steps=env.sim.engine.service_motion.steps))
        print(json.dumps(curve[-1]),flush=True)
    learner.save(out/'learner.pt')
    (out/'summary.json').write_text(json.dumps(dict(control_version=version,config=asdict(learner.config),
        epochs=curve,training_on_scored_day=False,training_budget_epochs=epochs),indent=2)+'\n')

def timetable_actions(env,observations):
    """Same 20-second opportunities; pace mainline and clear terminal paths.

    Never holds beyond mandatory readiness. Uses only present distance and the
    published target, not future train positions or disruptions.
    """
    result={};e=env.sim.engine
    for trip,o in observations.items():
        vehicle=o.vehicle_id
        if vehicle in e.service_motion.states:result[trip]=4;continue
        if vehicle in e.pending:
            task,_=e.pending[vehicle];route=e.pending_routes[vehicle][0][0]
            if not e.rolling.eligible(task,task.alternatives[0],route):result[trip]=4;continue
            segments=route.segments
        else:
            state=e.rolling.states.get(vehicle)
            if state is None:result[trip]=4;continue
            task=state['task'];segments=[dict(state['route'].segments[0],length_m=o.remaining_m)]
        result[trip]=4
        if task.target is not None and task.pace_to_target:
            for action in [1,2,3,4]:
                duration=Motion([dict(s,speed_cap_m_s=s['speed_cap_m_s']*SPEEDS[action]) for s in segments]).duration
                if e.now+duration<=task.target+1e-8:result[trip]=action;break
    return result

def evaluate(out,mode,checkpoint=None,version=VERSION):
    manifest(out,version);env=environment(version=version);observations=env.reset();counts=Counter();terminal_counts=Counter();last=time.monotonic()
    learner=None;checkpoint_hash=None
    if mode=='learned':
        meta=json.loads((checkpoint.parent/'summary.json').read_text())
        assert meta['control_version']==version,'Use a checkpoint trained for this environment version'
        checkpoint_hash=hashlib.sha256(checkpoint.read_bytes()).hexdigest()
        learner=Learner.load(checkpoint,expected_observation_version=version if version=='punctuality_v3' else 'legacy');learner.online.eval();learner.online.requires_grad_(False)
    updates=learner.updates if learner else None
    requested={d['instance_id'] for d in env.sim.all_requested}
    with (out/'actions.jsonl').open('w') as trace:
        while not env.done:
            actions=learner.act(observations,0) if learner else timetable_actions(env,observations)
            e=env.sim.engine
            for trip,o in observations.items():
                if trip not in requested:continue
                counts[actions[trip]]+=1
                pending=e.pending.get(o.vehicle_id)
                terminal=o.vehicle_id in e.service_motion.states or bool(pending and not e.rolling.eligible(pending[0],pending[0].alternatives[0],e.pending_routes[o.vehicle_id][0][0]))
                if terminal:terminal_counts[actions[trip]]+=1
                row=dict(trip_id=trip,time_s=o.time_s,action=actions[trip],terminal=terminal,
                    pending_departure=bool(pending),speed=o.speed_m_s,remaining_m=o.remaining_m,ready_in_s=o.ready_in_s)
                if version=='punctuality_v3':row['observation']=asdict(o)
                trace.write(json.dumps(row)+'\n')
            observations=env.step(actions).observations
            if time.monotonic()-last>25:
                print(json.dumps(dict(mode=mode,hours_from_scoring_start=(e.now-env.sim.start)/3600,
                    completed=sum(env.sim.records.get(t,{}).get('arrival_s') is not None for t in requested))),flush=True);last=time.monotonic()
    physical=env.sim.save_results(out/'physical')
    if learner:
        assert learner.updates==updates
        assert hashlib.sha256(checkpoint.read_bytes()).hexdigest()==checkpoint_hash
    result=dict(control_version=version,mode=mode,metrics=summarize(out/'physical'),
        checkpoint_sha256=checkpoint_hash,learning_during_evaluation=False,exploration=0,
        actions=dict(counts),terminal_actions=dict(terminal_counts),
        terminal_physical_steps=env.sim.engine.service_motion.steps,
        terminal_speed_errors=env.sim.engine.service_motion.speed_errors,
        physical_audit=physical['audit'],final_storage_complete=physical['final_storage_complete'])
    (out/'summary.json').write_text(json.dumps(result,indent=2)+'\n')
    compare_directories(ROOT/'mta_stage1/physical_results/calibrated_service_24h',out/'physical',out/'versus_frozen')
    print(json.dumps(result,indent=2),flush=True)

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('mode',choices=['train','timetable','learned'])
    p.add_argument('--output-dir',type=Path,required=True);p.add_argument('--epochs',type=int,default=3)
    p.add_argument('--checkpoint',type=Path);p.add_argument('--version',choices=['punctuality_v2','punctuality_v3'],default=VERSION);a=p.parse_args()
    if a.mode=='train':train(a.output_dir,a.epochs,a.version)
    else:evaluate(a.output_dir,a.mode,a.checkpoint,a.version)
