"""Collect real L-line transitions with a fixed policy; not a trained RL model."""
from pathlib import Path
from dataclasses import asdict
import argparse,json,sys,time,hashlib
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'mta_stage1/scripts'))
from run_physical_baseline import LBaseline
from rl_environment import TimedRLEnvironment,collect

def main(output,hours):
    output.mkdir(parents=True,exist_ok=False)
    env=TimedRLEnvironment(lambda:LBaseline('calibrated_service',hours))
    transitions=terminals=truncations=0;total_reward=0;last=time.monotonic()
    with (output/'transition_examples.jsonl').open('w') as example:
        for t in collect(env,lambda observations:{trip:4 for trip in observations}):
            transitions+=1;terminals+=t['terminated'];truncations+=t['truncated'];total_reward+=t['reward']
            if transitions<=30 or t['terminated']:
                example.write(json.dumps({**t,'observation':asdict(t['observation']),
                    'next_observation':asdict(t['next_observation']) if t['next_observation'] else None})+'\n')
            if time.monotonic()-last>30:
                print(json.dumps(dict(transitions=transitions,simulated_hours=(env.sim.engine.now-env.sim.fleet['initial_setup_utc_s'])/3600)),flush=True);last=time.monotonic()
    physical=env.sim.save_results(output/'physical')
    expected=sum(len(env.expected(trip)) for trip in env.finished)
    assert total_reward==len(env.reward_events)
    assert len({(r['trip_id'],r['stop_id']) for r in env.reward_events})==len(env.reward_events)
    assert terminals==len(env.finished)
    result=dict(policy='fixed maximum permitted speed; no learning',decision_interval_s=20,
                transitions=transitions,completed_learning_trips=terminals,truncated_learning_trips=truncations,
                total_stop_reward=total_reward,completed_trip_stop_count=expected,
                scored_trips=physical['requested_trips'],scored_completed=physical['completed_trips'],
                physical_audit=physical['audit'],source_sha256={name:hashlib.sha256((ROOT/'mta_stage1/scripts'/name).read_bytes()).hexdigest()
                    for name in ['rl_environment.py','rolling_motion.py','physical_core.py','run_physical_baseline.py']})
    (output/'summary.json').write_text(json.dumps(result,indent=2)+'\n')
    (output/'stop_rewards.json').write_text(json.dumps(env.reward_events,indent=2)+'\n')
    print(json.dumps(result,indent=2),flush=True)

if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--output-dir',required=True,type=Path);parser.add_argument('--hours',type=int,default=1)
    args=parser.parse_args();main(args.output_dir,args.hours)
