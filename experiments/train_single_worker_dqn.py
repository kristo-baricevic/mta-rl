"""Small CPU learner checks, not claims of MTA performance or full APEX scaling."""
from pathlib import Path
from dataclasses import asdict
import argparse,csv,json,sys,time,hashlib,platform
import numpy as np
import torch
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'mta_stage1/scripts'))
from apex_dqn import Learner,Config,SCHEMA
from rl_environment import Observation,TimedRLEnvironment,collect

def record_manifest(out):
    root=ROOT/'mta_stage1'
    original=json.loads((root/'physical_results/calibrated_service_24h/inputs_sha256.json').read_text())
    files=[root/key for key in original]+[Path(__file__),root/'scripts/apex_dqn.py',root/'scripts/rl_environment.py',root/'requirements-learner.lock']
    manifest=dict(python=platform.python_version(),torch=torch.__version__,numpy=np.__version__,device='cpu',
                  schema=SCHEMA,sha256={str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in files})
    (out/'manifest.json').write_text(json.dumps(manifest,indent=2)+'\n')

def signal(green,clock=0):
    return Observation('signal','toy_train',clock,0,100,300 if green else 0,1,1000000,0,False,(True,False,False,False,True))

def accuracy(learner):
    return sum(learner.act({'signal':signal(green)})['signal']==(4 if green else 0) for green in [False,True])/2

def toy(out,seed):
    learner=Learner(Config(seed=seed,gamma=.95,target_every=40,learning_rate=.002))
    before=accuracy(learner);curve=[];losses=[]
    for episode in range(500):
        green=False;current=signal(False);reward_sum=0
        for step in range(5):
            action=learner.act({'signal':current},max(.1,1-episode/350))['signal']
            terminal=action==4;reward=float(terminal and green);reward_sum+=reward
            following=None if terminal else signal(True,(step+1)*20)
            learner.add(dict(trip_id=f'toy-{episode}',observation=current,action=action,reward=reward,
                             next_observation=following,terminated=terminal,truncated=not terminal and step==4,elapsed_s=20))
            loss=learner.train()
            if loss is not None:losses.append(loss)
            current=following;green=True
            if terminal:break
        if episode%25==0:curve.append(dict(episode=episode,accuracy=accuracy(learner),updates=learner.updates))
    curve.append(dict(episode=500,accuracy=accuracy(learner),updates=learner.updates))
    with (out/'learning_curve.csv').open('w',newline='') as f:
        writer=csv.DictWriter(f,fieldnames=curve[0]);writer.writeheader();writer.writerows(curve)
    result=dict(task='wait at red signal, then go when green',seed=seed,before_accuracy=before,
                after_accuracy=accuracy(learner),random_expected_accuracy=.5,updates=learner.updates,
                all_losses_finite=bool(np.isfinite(losses).all()),config=asdict(learner.config))
    learner.save(out/'learner.pt');reloaded=Learner.load(out/'learner.pt')
    result['reload_accuracy']=accuracy(reloaded)
    (out/'summary.json').write_text(json.dumps(result,indent=2)+'\n')
    assert result['after_accuracy']==1 and result['reload_accuracy']==1 and result['all_losses_finite'],result
    return result

def line(out,seed,steps):
    from run_physical_baseline import LBaseline
    learner=Learner(Config(seed=seed));env=TimedRLEnvironment(lambda:LBaseline('calibrated_service',1))
    curve=[];reward=0;completed=0;transitions=0;last=time.monotonic()
    initial={k:v.clone() for k,v in learner.online.state_dict().items()}
    def policy(observations):
        epsilon=max(.1,1-learner.examples/10000)
        return learner.act(observations,epsilon)
    for t in collect(env,policy,max_steps=steps):
        learner.add(t);reward+=t['reward'];completed+=t['terminated'];transitions+=1
        if transitions%4==0:
            loss=learner.train()
            if loss is not None and learner.updates%25==0:
                curve.append(dict(transitions=transitions,updates=learner.updates,stop_rewards=reward,completed_trips=completed,loss=loss))
        if time.monotonic()-last>30:
            print(json.dumps(dict(transitions=transitions,updates=learner.updates,rewards=reward)),flush=True);last=time.monotonic()
    learner.flush();learner.save(out/'learner.pt')
    restored=Learner.load(out/'learner.pt')
    audit=env.sim.engine.audit();body=env.sim.engine.check_body_coverage(5);protection=env.sim.engine.rolling.report()
    result=dict(seed=seed,policy='epsilon-greedy online learner; not frozen evaluation',decision_intervals=steps,
                transitions=transitions,replay_examples=learner.examples,updates=learner.updates,
                stop_reward=reward,completed_learning_trips=completed,active_trips_at_collection_cutoff=len(env.observe()),
                simulated_hours=(env.sim.engine.now-env.sim.fleet['initial_setup_utc_s'])/3600,
                includes_warmup=True,scoring_start_reached=env.sim.engine.now>=env.sim.start,
                weights_changed=any(not torch.equal(v,initial[k]) for k,v in learner.online.state_dict().items()),
                checkpoint_predictions_match=all(torch.equal(v,restored.online.state_dict()[k]) for k,v in learner.online.state_dict().items()),
                audit=audit,body_coverage=body,protection=protection,config=asdict(learner.config),schema=SCHEMA)
    (out/'summary.json').write_text(json.dumps(result,indent=2)+'\n')
    if curve:
        with (out/'learning_curve.csv').open('w',newline='') as f:
            writer=csv.DictWriter(f,fieldnames=curve[0]);writer.writeheader();writer.writerows(curve)
    assert learner.updates>0 and result['weights_changed'] and result['checkpoint_predictions_match']
    assert not audit['occupancy_errors'] and not body['unprotected_body_samples'] and not body['motion_bounds_errors']
    assert protection['minimum_stopping_slack_m'] is None or protection['minimum_stopping_slack_m']>=-1e-4
    return result

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('mode',choices=['toy','line']);p.add_argument('--output-dir',type=Path,required=True)
    p.add_argument('--seed',type=int,default=7);p.add_argument('--steps',type=int,default=2000);a=p.parse_args()
    a.output_dir.mkdir(parents=True,exist_ok=False)
    record_manifest(a.output_dir)
    print(json.dumps(toy(a.output_dir,a.seed) if a.mode=='toy' else line(a.output_dir,a.seed,a.steps),indent=2),flush=True)
