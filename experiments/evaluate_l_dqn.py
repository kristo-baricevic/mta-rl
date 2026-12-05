"""Frozen full-day policy evaluation. No replay insertion or optimizer updates."""
from pathlib import Path
from collections import Counter
import argparse,json,sys,time,hashlib
import numpy as np
import torch
import pyarrow.parquet as pq
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'mta_stage1/scripts'))
from apex_dqn import Learner,encode
from rl_environment import TimedRLEnvironment
from run_physical_baseline import LBaseline
from summarize_punctuality import summarize
from train_single_worker_dqn import record_manifest

def main(out,checkpoint,mode,trace_actions=False,audit_motion=False):
    out.mkdir(parents=True,exist_ok=False);record_manifest(out)
    checkpoint_hash=hashlib.sha256(checkpoint.read_bytes()).hexdigest()
    learner=Learner.load(checkpoint);learner.online.eval();learner.online.requires_grad_(False)
    weights={k:v.clone() for k,v in learner.online.state_dict().items()};updates=learner.updates;examples=learner.examples
    env=TimedRLEnvironment(lambda:LBaseline('calibrated_service',24));observations=env.reset()
    counts=Counter();scored_counts=Counter();requested={d['instance_id'] for d in env.sim.all_requested}
    auditor=None
    if audit_motion:
        from audit_dqn_motion import MotionAudit
        auditor=MotionAudit(env,requested)
    progress=[];next_record=env.sim.engine.now;last=time.monotonic()
    trace=(out/'actions.jsonl').open('w') if trace_actions else None
    while not env.done:
        keys=sorted(observations);actions={}
        if keys:
            with torch.no_grad():
                q=learner.online(torch.tensor(np.stack([encode(observations[k]) for k in keys])))
                mask=torch.tensor([observations[k].action_mask for k in keys],dtype=torch.bool)
                selected=q.masked_fill(~mask,-torch.inf).argmax(dim=1).tolist()
            actions={k:(a if mode=='learned' else 4) for k,a in zip(keys,selected)}
            for trip,action in actions.items():
                counts[action]+=1
                if trip in requested:scored_counts[action]+=1
            if trace:
                for index,trip in enumerate(keys):
                    if trip not in requested:continue
                    o=observations[trip]
                    trace.write(json.dumps(dict(trip_id=trip,vehicle_id=o.vehicle_id,time_s=o.time_s,
                        action=actions[trip],q=q[index].tolist(),speed=o.speed_m_s,distance=o.remaining_m,
                        next_stop_lateness_s=o.next_stop_lateness_s,remaining_stops=o.remaining_stops,
                        ready_in_s=o.ready_in_s,ahead_m=o.nearest_train_ahead_m,locked=o.locked_movement))+'\n')
        if auditor:auditor.actions=actions
        result=env.step(actions);observations=result.observations
        if env.sim.engine.now>=next_record:
            row=dict(time_s=env.sim.engine.now,hours_from_scoring_start=(env.sim.engine.now-env.sim.start)/3600,
                     scored_completed=sum(env.sim.records.get(t,{}).get('arrival_s') is not None for t in requested),
                     active_trips=len(observations),scored_action_counts=dict(scored_counts))
            progress.append(row);next_record+=1800
        if time.monotonic()-last>30:
            print(json.dumps(progress[-1]),flush=True);last=time.monotonic()
    if trace:trace.close()
    summary=env.sim.save_results(out/'physical')
    assert learner.updates==updates and learner.examples==examples
    assert all(torch.equal(v,learner.online.state_dict()[k]) for k,v in weights.items())
    assert hashlib.sha256(checkpoint.read_bytes()).hexdigest()==checkpoint_hash
    reference=ROOT/'mta_stage1/physical_results/calibrated_service_24h'
    manifest=json.loads((ROOT/'mta_stage1/data/bundle_manifest.json').read_text())
    for row in manifest['files']:
        if row['path'].startswith('physical_results/calibrated_service_24h/'):
            assert hashlib.sha256((ROOT/'mta_stage1'/row['path']).read_bytes()).hexdigest()==row['sha256']
    assert {r['instance_id'] for r in pq.read_table(out/'physical/trips.parquet').to_pylist()}=={r['instance_id'] for r in pq.read_table(reference/'trips.parquet').to_pylist()}
    baseline_summary=json.loads((reference/'summary.json').read_text())
    result=dict(mode=mode,checkpoint=str(checkpoint),checkpoint_sha256=checkpoint_hash,
                learning_disabled=True,exploration=0,weights_and_checkpoint_unchanged=True,
                trained_policy_metrics=summarize(out/'physical'),timetable_metrics=summarize(reference),
                all_action_counts=dict(counts),scored_action_counts=dict(scored_counts),
                rolling_stopped_train_seconds=dict(policy=summary['audit']['rolling_stopped_seconds'],
                                                  timetable=baseline_summary['audit']['rolling_stopped_seconds']),
                stopped_time_scope='Sum of stopped time for trains in rolling mainline movements, including warmup and drain; excludes ordinary station/yard waiting.',
                unstarted_trips=summary['unstarted_trips'],unfinished_trips=summary['unfinished_trips'],
                final_storage_complete=summary['final_storage_complete'],audit=summary['audit'])
    (out/'comparison.json').write_text(json.dumps(result,indent=2)+'\n')
    (out/'progress.json').write_text(json.dumps(progress,indent=2)+'\n')
    from compare_station_arrivals import compare_directories
    compare_directories(reference,out/'physical',out)
    if auditor:
        (out/'motion_audit.json').write_text(json.dumps(auditor.report(),indent=2)+'\n')
        assert auditor.violations==0
    print(json.dumps(result,indent=2),flush=True)

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--output-dir',type=Path,required=True)
    p.add_argument('--checkpoint',type=Path,default=ROOT/'runs/dqn_l_line_verified/learner.pt')
    p.add_argument('--mode',choices=['learned','maximum_speed'],default='learned');p.add_argument('--trace-actions',action='store_true')
    p.add_argument('--audit-motion',action='store_true');args=p.parse_args()
    main(args.output_dir,args.checkpoint,args.mode,args.trace_actions,args.audit_motion)
