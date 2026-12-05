"""Compare every requested stop; final-only punctuality is insufficient."""
from pathlib import Path
from collections import defaultdict
import argparse
import csv
import json
import statistics
import pyarrow.parquet as pq

ROOT=Path(__file__).resolve().parents[1]

def compare_rows(schedule,baseline,policy):
    def index(records):
        result={}
        for row in records:
            key=(row['instance_id'],row['stop_id'])
            if key not in schedule:continue
            if key in result:raise ValueError(f'Duplicate stop: {key}')
            result[key]=row
        return result
    base,new=index(baseline),index(policy)
    rows=[]
    for key,target in sorted(schedule.items()):
        a=base.get(key,{}).get('arrival_s');b=new.get(key,{}).get('arrival_s')
        rows.append(dict(instance_id=key[0],stop_id=key[1],scheduled_arrival_s=target,
            baseline_arrival_s=a,policy_arrival_s=b,
            baseline_signed_error_s=None if a is None else a-target,
            policy_signed_error_s=None if b is None else b-target,
            policy_minus_baseline_s=None if a is None or b is None else b-a))
    result={'expected_stops':len(schedule)}
    for name in ['baseline','policy']:
        errors=[r[f'{name}_signed_error_s'] for r in rows if r[f'{name}_signed_error_s'] is not None]
        result[name]=dict(observed=len(errors),missing=len(schedule)-len(errors),
            within_one_minute=sum(e<=60 for e in errors),
            late_over_one_minute=sum(e>60 for e in errors),
            mean_lateness_s=statistics.mean(max(0,e) for e in errors) if errors else None,
            mean_signed_error_s=statistics.mean(errors) if errors else None,
            max_lateness_s=max([0]+errors))
    differences=[r['policy_minus_baseline_s'] for r in rows if r['policy_minus_baseline_s'] is not None]
    result.update(matched_actual_arrivals=sum(abs(d)<1e-6 for d in differences),
        policy_earlier=sum(d < -1e-6 for d in differences),policy_later=sum(d>1e-6 for d in differences),
        largest_earlier_s=min(differences,default=None),largest_later_s=max(differences,default=None))
    return result,rows

def compare_directories(baseline,policy,output):
    output.mkdir(parents=True,exist_ok=True)
    read=lambda d,n:pq.read_table(d/f'{n}.parquet').to_pylist()
    requested={r['instance_id'] for r in read(policy,'trips')}
    assert requested=={r['instance_id'] for r in read(baseline,'trips')}
    duties={r['instance_id']:r for r in read(policy,'resolved_duties') if r['instance_id'] in requested}
    times=defaultdict(list)
    for row in read(ROOT/'mta_stage1/data','stop_times'):times[row['trip_id']].append(row)
    schedule={};finals=set();final_indices={}
    for trip,duty in duties.items():
        stops=sorted(times[duty['source_trip_id']],key=lambda r:r['stop_sequence'])
        for stop in stops[1:]:schedule[trip,stop['stop_id']]=duty['service_epoch_utc_s']+stop['arrival_s']
        finals.add((trip,stops[-1]['stop_id']));final_indices[trip]=len(stops)-2
    assert duties.keys()==requested
    a,b=read(baseline,'stops'),read(policy,'stops')
    result,rows=compare_rows(schedule,a,b)
    result['intermediate'],_=compare_rows({k:v for k,v in schedule.items() if k not in finals},a,b)
    result['final'],_=compare_rows({k:v for k,v in schedule.items() if k in finals},a,b)
    moves=[]
    for directory in [baseline,policy]:
        indexed={r['label']:r for r in read(directory,'movements')}
        moves.append({trip:indexed.get(f'service:{trip}:{i}') for trip,i in final_indices.items()})
    details=[]
    for trip in sorted(requested):
        left,right=(m[trip] for m in moves)
        if left is None or right is None:continue
        details.append(dict(instance_id=trip,
            baseline_start_s=left['motion_start_s'],policy_start_s=right['motion_start_s'],
            baseline_end_s=left['end_s'],policy_end_s=right['end_s'],
            baseline_duration_s=left['end_s']-left['motion_start_s'],
            policy_duration_s=right['end_s']-right['motion_start_s'],
            baseline_choice=left['choice'],policy_choice=right['choice']))
    result['final_leg']=dict(compared=len(details),
        same_start=sum(abs(d['policy_start_s']-d['baseline_start_s'])<1e-6 for d in details),
        same_duration=sum(abs(d['policy_duration_s']-d['baseline_duration_s'])<1e-6 for d in details),
        same_choice=sum(d['policy_choice']==d['baseline_choice'] for d in details))
    with (output/'station_arrivals.csv').open('w') as f:
        writer=csv.DictWriter(f,fieldnames=list(rows[0]));writer.writeheader();writer.writerows(rows)
    (output/'station_comparison.json').write_text(json.dumps(result,indent=2)+'\n')
    (output/'final_legs.json').write_text(json.dumps(details,indent=2)+'\n')
    return result

if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--baseline',type=Path,default=ROOT/'mta_stage1/physical_results/calibrated_service_24h')
    parser.add_argument('--policy',type=Path,required=True);parser.add_argument('--output-dir',type=Path,required=True)
    args=parser.parse_args();print(json.dumps(compare_directories(args.baseline,args.policy,args.output_dir),indent=2))
