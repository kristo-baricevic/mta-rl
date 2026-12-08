"""Assign the real calendar using timed paths and a finite set of positions."""
import argparse
from collections import Counter,defaultdict
from datetime import datetime
import hashlib
import json
from pathlib import Path
import pyarrow as pa
import pyarrow.parquet as pq
from expanded_fleet import assign_fleet,FleetAssignmentError
from expanded_operating import load_profiles
from expanded_schedule import load_schedule
from initial_terminal_positions import initial_terminal_positions

ROOT=Path(__file__).resolve().parents[1]


def build(paths,movements,timings,output,days=7,terminal_departures=None,reuse_policy='earliest'):
    output.mkdir(parents=True,exist_ok=False)
    config=load_profiles()
    lplan=json.loads((ROOT/'configs/l_fleet_plan.json').read_text())
    start=lplan['scoring_start_utc_s'];end=start+days*86400;setup=lplan['initial_setup_utc_s']
    warmup=datetime.fromisoformat(lplan['warmup_service_date']+'T00:00:00-05:00').timestamp()
    schedule=load_schedule(warmup,end,zero_minimum_walk_s=config['walking_zero_minimum']['low_s'])
    trips=[t for t in schedule['trips'] if t['service']!='L' and t['stops'][0]['departure_s']>=warmup]
    pq.write_table(pa.Table.from_pylist(trips),output/'trips.parquet',compression='zstd')
    endpoints=json.loads((movements/'endpoints.json').read_text())
    station={e['id']:e['point']['platform_id'][:-1] for e in endpoints}
    mapping={(p['pattern_id'],p['role']):e['id'] for e in endpoints for p in e['patterns']}
    inputs=[dict(id=t['id'],service=t['service'],pattern_id=t['pattern_id'],vehicle_class=config['service_classes'][t['service']],
        origin=mapping[t['pattern_id'],'departure'],destination=mapping[t['pattern_id'],'arrival'],
        departure_s=t['stops'][0]['departure_s'],arrival_s=t['stops'][-1]['arrival_s']) for t in trips]
    rows=pq.read_table(timings/'timings.parquet').to_pylist()
    moves=[dict(vehicle_class=r['vehicle_class'],from_platform=r['from_endpoint'],to_platform=r['to_endpoint'],
                duration_s=r['planning_seconds'],path_id=r['id'],
                local_terminal=station[r['from_endpoint']]==station[r['to_endpoint']]) for r in rows if r['kind']=='reposition']
    approval=json.loads((ROOT/'configs/expanded_physical_assumptions.json').read_text()).get('terminal_departure_rule')
    if approval:
        if terminal_departures is None:raise ValueError('Approved terminal departures must be supplied')
        report=json.loads((terminal_departures/'manifest.json').read_text())
        if not report['active'] or report['approval']!=approval:raise ValueError('Terminal departure approval mismatch')
        for r in json.loads((terminal_departures/'candidates.json').read_text()):
            if not r.get('outside_terminal_path_unchanged'):raise ValueError('Departure changes prescribed mainline')
            moves.append(dict(vehicle_class=r['vehicle_class'],from_platform=r['from_endpoint'],to_platform=r['to_endpoint'],
                to_pattern=r['to_pattern'],duration_s=r['preparation_seconds'],path_id=r['id'],local_terminal=True))
    initial=defaultdict(list)
    for r in rows:
        if r['kind']=='put_in':initial[r['from_slot']].append(dict(to_platform=r['to_endpoint'],vehicle_class=r['vehicle_class'],
            duration_s=r['planning_seconds'],path_id=r['id']))
    audit_path=timings/'access_audit.json'
    obstructed=json.loads(audit_path.read_text()) if audit_path.exists() else {}
    slots=[dict(s,initial_moves=initial[s['id']],access_obstructions=len(obstructed.get(s['id'],()))) for s in json.loads((movements/'storage_positions.json').read_text())]
    classes={key:{p['name']:p['value'] for p in r['parameters']} for key,r in config['classes'].items()}
    op={r['name']:r['value'] for r in config['operating']}
    earliest_leg={}
    for trip in trips:
        for index,stop in enumerate(trip['stops'][:-1]):
            key=trip['pattern_id'],index
            earliest_leg[key]=min(earliest_leg.get(key,float('inf')),stop['departure_s'])
    passages=[]
    for pattern in {t['pattern_id'] for t in trips}:
        path=json.loads((paths/(pattern+'.json')).read_text())
        length=classes[config['service_classes'][path['service']]]['length']
        for index,leg in enumerate(path['chosen']['legs']):
            for s in leg['segments']:
                passages.append(dict(part_id=s['part_id'],lo_m=min(s['from_m'],s['to_m'])-length/2,
                    hi_m=max(s['from_m'],s['to_m'])+length/2,time_s=earliest_leg[pattern,index]))
    terminal_slots=initial_terminal_positions(endpoints,inputs,classes,margin=op['protection_margin'],
                                             preparation_s=op['terminal_preparation'],passages=passages)
    slots.extend(terminal_slots)
    (output/'initial_position_candidates.json').write_text(json.dumps(slots,indent=2))
    try:result=assign_fleet(inputs,slots,moves,setup_s=setup,reuse_policy=reuse_policy)
    except FleetAssignmentError as exc:
        (output/'failure.json').write_text(json.dumps(dict(error=str(exc),requested_trips=len(inputs),available_positions=len(slots)),indent=2))
        (output/'failure_trace.json').write_text(json.dumps(exc.details,indent=2))
        raise
    result.update(setup_s=setup,warmup_start_s=warmup,scoring_start_s=start,service_end_s=end,finish_cutoff_s=end+7200,
        initial_fleet_by_class=dict(Counter(v['vehicle_class'] for v in result['initial_vehicles'])),
        warmup_trips=sum(t['departure_s']<start for t in inputs),
        scored_trips=sum(t['departure_s']>=start for t in inputs),
        ready_for_simulation=False,remaining='Assign intermediate/final storage; execute paths with shared occupancy',
        source_sha256={str(p):hashlib.sha256(p.read_bytes()).hexdigest() for p in (movements/'endpoints.json',
            movements/'storage_positions.json',timings/'timings.parquet',paths/'coverage.json',ROOT/'configs/l_fleet_plan.json',
            ROOT/'configs/expanded_operating_assumptions.json',Path(__file__),Path(__file__).with_name('expanded_fleet.py'))})
    (output/'fleet_plan.json').write_text(json.dumps(result,indent=2))
    pq.write_table(pa.Table.from_pylist(inputs),output/'requested_trips.parquet',compression='zstd')
    print(json.dumps({k:v for k,v in result.items() if k not in ('assignments','initial_vehicles','source_sha256')},indent=2))
    return result


if __name__=='__main__':
    p=argparse.ArgumentParser()
    for arg in ('paths','movements','timings','output-dir'):p.add_argument('--'+arg,required=True,type=Path)
    p.add_argument('--days',type=int,choices=[7,28],default=7);p.add_argument('--terminal-departures',type=Path)
    p.add_argument('--reuse-policy',choices=['earliest','latest_local'],default='earliest')
    a=p.parse_args();build(a.paths,a.movements,a.timings,a.output_dir,a.days,a.terminal_departures,reuse_policy=a.reuse_policy)
