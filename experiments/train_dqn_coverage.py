"""Coverage experiment: retain original learner settings and reward, train longer.

Train only before the existing scored-day start; stop at the last whole 20s
tick before it. Evaluation still uses the untouched next-day reference.
"""
from pathlib import Path
from dataclasses import asdict
import sys,json,csv,argparse,time,hashlib
import torch
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'mta_stage1/scripts'))
from apex_dqn import Learner,Config
from rl_environment import TimedRLEnvironment,collect
from run_physical_baseline import LBaseline
from train_single_worker_dqn import record_manifest

def train(out,epochs,gamma=.99):
    out.mkdir(parents=True,exist_ok=False);record_manifest(out)
    manifest=json.loads((out/'manifest.json').read_text())
    manifest['sha256'][str(Path(__file__).relative_to(ROOT))]=hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
    (out/'manifest.json').write_text(json.dumps(manifest,indent=2)+'\n')
    model=Learner(Config(seed=7,gamma=gamma));count=0;curve=[];last=time.monotonic()
    for epoch in range(epochs):
        env=TimedRLEnvironment(lambda:LBaseline('calibrated_service',1));env.reset()
        ticks=int((env.sim.start-env.sim.engine.now)//20)
        total_reward=completed=0
        def policy(obs):return model.act(obs,max(.1,1-model.examples/10000))
        for t in collect(env,policy,max_steps=ticks):
            model.add(t);count+=1;total_reward+=t['reward'];completed+=t['terminated']
            if count%4==0:model.train()
            if time.monotonic()-last>30:
                print(json.dumps(dict(epoch=epoch+1,examples=model.examples,updates=model.updates,stops=total_reward)),flush=True);last=time.monotonic()
        model.flush()
        assert env.sim.engine.now<env.sim.start
        audit=env.sim.engine.audit();assert not audit['occupancy_errors']
        curve.append(dict(epoch=epoch+1,examples=model.examples,updates=model.updates,stop_reward=total_reward,
                          completed_trips=completed,active_trips=len(env.observe()),last_training_time_s=env.sim.engine.now,
                          scoring_start_s=env.sim.start))
        model.save(out/f'epoch_{epoch+1}.pt')
        print(json.dumps(curve[-1]),flush=True)
    model.save(out/'learner.pt')
    result=dict(change='full pre-scoring training coverage; stop reward unchanged; discount recorded in config',
                config=asdict(model.config),epochs=curve,trained_on_scored_day=False)
    (out/'summary.json').write_text(json.dumps(result,indent=2)+'\n')
    with (out/'learning_curve.csv').open('w',newline='') as f:
        writer=csv.DictWriter(f,fieldnames=curve[0]);writer.writeheader();writer.writerows(curve)
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--output-dir',type=Path,required=True);p.add_argument('--epochs',type=int,default=1);p.add_argument('--gamma',type=float,default=.99);a=p.parse_args();train(a.output_dir,a.epochs,a.gamma)
