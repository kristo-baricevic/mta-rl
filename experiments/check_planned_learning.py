"""Task 3.1 deterministic learning check; not an MTA experiment budget.

Wait one decision, then complete a stop. Leaving immediately yields no stop.
The three-step return can learn this known answer without a target-copy cycle.
"""
from pathlib import Path
import sys,json,argparse,csv,time
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'mta_stage1/scripts'))
from planned_environment import VehicleObservation,FEATURES
from apex_dqn import Learner,Config


def observation(step):
    values=[0.]*len(FEATURES)
    for key,value in [('ready_in',20 if step==0 else 0),('active',1),('remaining_stops',1),('scenario_remaining',100-step*20)]:
        values[FEATURES.index(key)]=value
    return VehicleObservation('train','trip',step*20,True,0.,(True,True,True),tuple(values))


def score(learner):
    actions=[learner.act({'train':observation(step)})['train'] for step in (0,1)]
    return dict(actions=actions,correct=int(actions[0]==0)+int(actions[1]>0))


def run(out,budget=20000):
    out.mkdir(parents=True,exist_ok=False)
    learner=Learner(Config.planned());accepted=0;episode=0;curve=[];start=time.monotonic()
    while accepted<budget:
        current=observation(0)
        for step in range(5):
            action=learner.act({'train':current},.1)['train'];accepted+=1
            terminal=action>0 or step==4
            following=None if terminal else observation(step+1)
            learner.add(dict(trip_id=str(episode),observation=current,action=action,reward=float(action>0 and step>0),
                next_observation=following,terminated=terminal,truncated=False,elapsed_s=20))
            learner.config.beta=.4+.6*min(1.,accepted/budget)
            if accepted>5000 and (accepted-5000)%256==0:learner.train()
            if accepted%1000==0:curve.append(dict(accepted=accepted,updates=learner.updates,**score(learner)))
            current=following
            if terminal or accepted==budget:break
        episode+=1
    result=dict(purpose='Known-answer learner correctness check, not MTA training or final budget selection',
        accepted=accepted,updates=learner.updates,wall_seconds=time.monotonic()-start,**score(learner))
    learner.save(out/'learner.pt')
    (out/'learning_curve.json').write_text(json.dumps(curve,indent=2));(out/'result.json').write_text(json.dumps(result,indent=2))
    print(json.dumps(result,indent=2),flush=True)
    if result['correct']!=2:raise AssertionError('Known waiting decision not learned; scaling gate remains closed')
    return result


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--output-dir',type=Path,required=True)
    p.add_argument('--transitions',type=int,default=20000)
    args=p.parse_args();run(args.output_dir,args.transitions)
