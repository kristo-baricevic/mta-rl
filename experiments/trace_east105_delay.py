"""Replay the East 105 St outlier and run isolated action interventions.

Never modifies the checkpoint, simulator rules, timetable, or frozen baseline.
Interventions are diagnostic comparisons, not newly trained policies.
"""
from pathlib import Path
import sys,json,argparse,time,hashlib
import numpy as np
import torch
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'mta_stage1/scripts'))
from run_punctuality_v2 import environment,timetable_actions
from apex_dqn import Learner,encode

TRIP='2026-11-16|BFA26GEN-L054-Weekday-00_057700_L..S21R'
LEADER='2026-11-16|BFA26GEN-L054-Weekday-00_057450_L..S21R'
TARGET=1794841920.;START=TARGET-300;END=TARGET+400

def trace(out,mode):
    out.mkdir(parents=True,exist_ok=False)
    env=environment(version='punctuality_v3');obs=env.reset();e=env.sim.engine
    checkpoint=ROOT/'runs/punctuality_v3/final_training/learner.pt'
    checkpoint_hash=hashlib.sha256(checkpoint.read_bytes()).hexdigest()
    learner=Learner.load(checkpoint,expected_observation_version='punctuality_v3') if mode!='timetable' else None
    if learner:learner.online.eval();learner.online.requires_grad_(False)
    current={};steps=[];decisions=[];pending=[];last=time.monotonic();original=e.rolling.advance
    def describe(vehicle):
        if vehicle in e.pending:
            task,age=e.pending[vehicle]
            return dict(label=task.label,status='pending',earliest=task.earliest)
        if vehicle in e.rolling.states:
            s=e.rolling.states[vehicle];return dict(label=s['task'].label,status='rolling',speed=s['speed'])
        if vehicle in e.service_motion.states:
            s=e.service_motion.states[vehicle];return dict(label=s['task'].label,status='terminal',speed=s['speed'])
        move=next((m for m in reversed(e.moves) if m['vehicle_id']==vehicle and m['start_s']<=e.now and (m['end_s'] is None or m['end_s']>=e.now)),None)
        return dict(label=move['label'] if move else None,status='atomic' if move else 'parked')
    def advance(dt):
        if START<=e.now<=END and 'L007' in e.pending:
            task,_=e.pending['L007']
            pending.append(dict(time_s=e.now,label=task.label,earliest=task.earliest,
                choices=[dict(choice=i,blockers=[dict(owner=v,owner_state=describe(v)) for v in sorted({e.p.owner[r] for route in routes for r in route.resources if r in e.p.owner and e.p.owner[r]!='L007'})]) for i,routes in enumerate(e.pending_routes['L007'])]))
        row=None;s=e.rolling.states.get('L012')
        if START<=e.now<=END and s and s['task'].label==f'service:{TRIP}:21':
            route=s['route'];blocked=[(enter-1e-5,r,e.p.owner[r]) for r,(enter,leave) in route.spans.items()
                if leave>s['x']-1e-7 and e.p.owner.get(r,'L012')!='L012']
            limit=min([route.distance]+[b[0] for b in blocked])
            limiting=[dict(resource=r,owner=v,owner_state=describe(v),limit_m=d)
                for d,r,v in blocked if abs(d-limit)<1e-6]
            row=dict(time_s=e.now,dt=dt,x=s['x'],speed=s['speed'],cap=s['cap'],
                remaining_m=route.distance-s['x'],free_m=max(0,limit-s['x']),
                action=current.get(TRIP),blockers=limiting)
        updates=original(dt)
        if row:
            _,x,speed=next(u for u in updates if u[0]=='L012')
            row.update(distance_m=x-row['x'],speed_after=speed);steps.append(row)
        return updates
    e.rolling.advance=advance
    while e.now<END:
        actions=learner.act(obs) if learner else timetable_actions(env,obs)
        if mode=='target_maximum' and TRIP in obs and obs[TRIP].remaining_stops==2:actions[TRIP]=4
        if mode=='leader_one_action' and abs(e.now-(TARGET+50))<1e-6:actions[LEADER]=4
        current=actions
        if START<=e.now<=END:
            for trip,o in obs.items():
                if o.vehicle_id not in ('L001','L007','L012','L014','L021'):continue
                q=None
                if learner:
                    with torch.no_grad():q=learner.online(torch.tensor(encode(o,'punctuality_v3'))).tolist()
                decisions.append(dict(trip_id=trip,vehicle_id=o.vehicle_id,time_s=e.now,
                    action=actions[trip],q=q,observation=vars(o),state=describe(o.vehicle_id)))
        obs=env.step(actions).observations
        if time.monotonic()-last>25:
            print(json.dumps(dict(mode=mode,hours_to_event=(TARGET-e.now)/3600)),flush=True);last=time.monotonic()
    related={b['owner'] for row in steps for b in row['blockers']}|{'L012','L014','L021'}
    moves=[m for m in e.moves if m['vehicle_id'] in related and m['start_s']<=END and (m['end_s'] is None or m['end_s']>=START)]
    result=dict(mode=mode,target_trip=TRIP,scheduled_arrival_s=TARGET,
        diagnostic_only=True,full_day_evaluation=False,
        script_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        trip_stops=[s for s in env.sim.stops if s['instance_id']==TRIP],
        moves=moves,deferrals=[d for d in e.coordinator.deferrals.values() if d['vehicle_id'] in related and d['last_s']>=START],
        checkpoint_sha256=checkpoint_hash,engine_time_s=e.now,
        physical_audit=e.audit())
    assert hashlib.sha256(checkpoint.read_bytes()).hexdigest()==checkpoint_hash
    assert not result['physical_audit']['occupancy_errors']
    for name,data in [('summary',result),('motion',steps),('decisions',decisions),('pending',pending)]:
        (out/f'{name}.json').write_text(json.dumps(data,indent=2)+'\n')
    print(json.dumps(dict(mode=mode,arrival=next(s['arrival_s'] for s in result['trip_stops'] if s['stop_id']=='L28S'),motion_steps=len(steps),owners=sorted(related))),flush=True)

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--mode',choices=['timetable','learned','target_maximum','leader_one_action'],required=True)
    p.add_argument('--output-dir',type=Path,required=True);args=p.parse_args();trace(args.output_dir,args.mode)
