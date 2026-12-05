"""Development control check, not a research experiment or training run.

Repeat the same real L-line state, change one train's action for 60 seconds,
then resume maximum speed. The baseline files and timetable are read only.
"""
from pathlib import Path
import sys,json,argparse
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'mta_stage1/scripts'))
from rl_environment import TimedRLEnvironment
from run_physical_baseline import LBaseline
from audit_dqn_motion import MotionAudit

def run(action):
    env=TimedRLEnvironment(lambda:LBaseline('calibrated_service',1));observations=env.reset()
    for _ in range(1200):
        candidates=[o for o in observations.values() if not o.locked_movement and o.speed_m_s>0 and o.remaining_m>500]
        if candidates:break
        observations=env.step({t:4 for t in observations}).observations
    else:raise AssertionError('No moving L-line train found')
    selected=sorted(candidates,key=lambda o:o.trip_id)[0];trip=selected.trip_id
    stop=env.expected(trip)[env.progress.get(trip,0)]['stop_id']
    auditor=MotionAudit(env,{trip});samples=[]
    for i in range(300):
        actions={t:4 for t in observations}
        if i<3 and trip in observations and observations[trip].action_mask[action]:actions[trip]=action
        auditor.actions=actions
        observations=env.step(actions).observations
        if i<3:
            samples.append(dict(time_s=env.sim.engine.now,position=list(env.sim.engine.positions[selected.vehicle_id]),
                speed_m_s=observations[trip].speed_m_s if trip in observations else None))
        reached=next((e for e in env.reward_events if e['trip_id']==trip and e['stop_id']==stop),None)
        if reached:break
    else:raise AssertionError('Probe failed to reach next station')
    assert not auditor.violations
    return dict(action=action,initial_observation=selected.__dict__,next_stop=stop,
        arrival_s=reached['time_s'],pulse_samples=samples,motion_audit=auditor.report())

if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--output',type=Path,required=True);args=parser.parse_args()
    rows=[run(a) for a in [4,2,0]]
    assert all(r['initial_observation']==rows[0]['initial_observation'] for r in rows)
    assert rows[0]['arrival_s']<rows[1]['arrival_s']<rows[2]['arrival_s']
    assert rows[2]['pulse_samples'][1]['position']==rows[2]['pulse_samples'][2]['position']
    for row in rows:row['arrival_difference_from_maximum_s']=row['arrival_s']-rows[0]['arrival_s']
    args.output.parent.mkdir(parents=True,exist_ok=True);args.output.write_text(json.dumps(rows,indent=2)+'\n')
    print(json.dumps([{k:r[k] for k in ['action','next_stop','arrival_difference_from_maximum_s','pulse_samples']} for r in rows],indent=2))
