"""Independent initializations, equal accepted-transition budget, fixed tests."""
from pathlib import Path
import argparse,json,time,multiprocessing
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict
from run_punctuality_v2 import environment,evaluate,manifest
from apex_dqn import Learner,Config
from rl_environment import collect


def one(args):
    seed,budget,root=args;out=root/f'seed_{seed}';manifest(out,'punctuality_v3')
    learner=Learner(Config(seed=seed,gamma=.95,observation_version='punctuality_v3'))
    accepted=0;epoch=0;start=time.monotonic();last=start
    while accepted<budget:
        env=environment(1,'punctuality_v3');env.reset();epoch+=1
        ticks=int((env.sim.start-env.sim.engine.now)//20)
        for row in collect(env,lambda obs:learner.act(obs,max(.05,1-accepted/30000)),max_steps=ticks):
            learner.add(row);accepted+=1
            if accepted%4==0:learner.train()
            if time.monotonic()-last>30:
                print(json.dumps(dict(seed=seed,accepted=accepted,budget=budget,epoch=epoch)),flush=True);last=time.monotonic()
            if accepted==budget:break
        learner.flush()
        assert env.sim.engine.now<env.sim.start
        assert not env.sim.engine.audit()['occupancy_errors']
    assert learner.examples==budget
    learner.save(out/'learner.pt')
    (out/'summary.json').write_text(json.dumps(dict(control_version='punctuality_v3',seed=seed,
        accepted=accepted,examples=learner.examples,updates=learner.updates,config=asdict(learner.config),
        training_on_scored_day=False,wall_seconds=time.monotonic()-start),indent=2))
    evaluate(out/'evaluation','learned',out/'learner.pt','punctuality_v3')
    return json.loads((out/'evaluation/summary.json').read_text())


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--output-dir',type=Path,required=True)
    p.add_argument('--budget',type=int,default=100000);p.add_argument('--seeds',type=int,nargs='+',default=[7,19,43])
    a=p.parse_args();a.output_dir.mkdir(parents=True,exist_ok=False)
    (a.output_dir/'design.json').write_text(json.dumps(dict(seeds=a.seeds,accepted_transitions=a.budget,
        checkpoint_selection='fixed budget final',evaluation='full nominal L day',new_independent_initializations=True),indent=2))
    with ProcessPoolExecutor(max_workers=2,mp_context=multiprocessing.get_context('spawn')) as pool:
        rows=list(pool.map(one,[(s,a.budget,a.output_dir) for s in a.seeds]))
    (a.output_dir/'results.json').write_text(json.dumps(rows,indent=2))
