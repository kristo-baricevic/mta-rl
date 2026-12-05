"""Prepare fixed nominal yard lead times from a previous physical diagnostic.

Only completed, single-phase initial empty journeys are measured. Reversing
movements keep their nominal timing because their terminal admission order
requires joint planning. This is development calibration, never online access
to a future disruption or a scored test outcome.
"""
import argparse,json,shutil
from pathlib import Path
import pyarrow.parquet as pq
from expanded_baseline import MovementLibrary
from expanded_operating import load_profiles

def build(fleet,timings,observed,output):
    lib=MovementLibrary(timings,load_profiles());plan=json.loads((fleet/'fleet_plan.json').read_text());by={}
    for r in pq.read_table(observed/'movements.parquet').to_pylist():by.setdefault(r['vehicle_id'],[]).append(r)
    changes=[]
    for a in plan['assignments']:
        if a['previous_trip_id'] is not None or a['movement_id'].startswith('initial-terminal:'):continue
        row=lib.get(a['movement_id']);phases=row['phases'];moving=[i for i,p in enumerate(phases) if p['segments']]
        if len(moving)!=1:continue
        records=[]
        for r in by.get(a['vehicle_id'],[]):
            if r['label']!='expanded_empty:'+a['movement_id']:break
            records.append(r)
        if len(records)!=1 or records[0]['end_s'] is None:continue
        observed_seconds=records[0]['end_s']-records[0]['start_s']+sum(p.get('pause_before_s',0) for p in phases)
        advance=max(0.,observed_seconds-row['planning_seconds'])
        if advance:
            a['initial_dispatch_advance_s']=advance
            changes.append(dict(vehicle_id=a['vehicle_id'],trip_id=a['trip_id'],advance_s=advance,observed_seconds=observed_seconds,nominal_seconds=row['planning_seconds']))
    output.mkdir(parents=True,exist_ok=False)
    for name in ['trips.parquet','requested_trips.parquet','initial_position_candidates.json']:shutil.copyfile(fleet/name,output/name)
    (output/'fleet_plan.json').write_text(json.dumps(plan,indent=2))
    (output/'calibration.json').write_text(json.dumps(dict(source=str(observed),changes=changes,limitation='Nominal development calibration; later initial trips without observations retain nominal lead time'),indent=2))

if __name__=='__main__':
    p=argparse.ArgumentParser()
    for k in ['fleet','timings','observed','output']:p.add_argument('--'+k,type=Path,required=True)
    a=p.parse_args();build(a.fleet,a.timings,a.observed,a.output)
