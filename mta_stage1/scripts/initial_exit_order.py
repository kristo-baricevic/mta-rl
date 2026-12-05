"""Keep the finite fleet and duties; move obstructing initial trains to free bays."""
import argparse,copy,json,shutil
from pathlib import Path
from expanded_baseline import MovementLibrary
from expanded_operating import load_profiles


def obstruction(parked,moving):
    delay=parked['start']-moving['start']
    if delay<=0:return 0.
    return delay if any(p==parked['part'] and min(b,parked['hi'])>max(a,parked['lo'])+1e-6
        for p,a,b in moving['path']) else 0.


def improve_positions(current,options):
    current=dict(current);changes=[]
    while True:
        scores={v:sum(obstruction(row,other) for w,other in current.items() if w!=v) for v,row in current.items()}
        used={r['slot'] for r in current.values()};changed=False
        for v in sorted(current,key=lambda v:(-scores[v],v)):
            if not scores[v]:break
            old=current[v]
            cost=lambda row:sum(obstruction(row,other)+obstruction(other,row) for w,other in current.items() if w!=v)
            before=cost(old);best=(before,old['slot'],old)
            for row in options.get(v,()):
                if row['slot'] in used and row['slot']!=old['slot']:continue
                score=cost(row)
                if (score,row['slot'])<best[:2]:best=(score,row['slot'],row)
            if best[0]<before-1e-6:
                current[v]=best[2];changes.append(dict(vehicle_id=v,from_slot=old['slot'],to_slot=best[1],
                    before_score=before,after_score=best[0]));changed=True;break
        if not changed:return current,changes


def build(fleet,timings,output):
    output.mkdir(parents=True,exist_ok=False)
    plan=json.loads((fleet/'fleet_plan.json').read_text());slots=json.loads((fleet/'initial_position_candidates.json').read_text())
    by_slot={s['id']:s for s in slots};config=load_profiles();lib=MovementLibrary(timings,config)
    initial={v['vehicle_id']:v for v in plan['initial_vehicles']};first={}
    for a in plan['assignments']:first.setdefault(a['vehicle_id'],a)
    used={v['slot_id'] for v in initial.values()};current={};options={};by_destination={}
    for row in lib.index.values():
        if row['kind']=='put_in':by_destination.setdefault((row['vehicle_class'],row['to_endpoint']),[]).append(row)
    def option(vehicle,slot,key):
        cls=initial[vehicle]['vehicle_class'];half=lib.classes[cls]['length']/2+lib.op['protection_margin']/2
        if key.startswith('initial-terminal:'):start=first[vehicle]['scheduled_departure_s'];segments=[]
        else:
            row=lib.get(key);start=first[vehicle]['scheduled_departure_s']-row['planning_seconds']-lib.op['minimum_station_stop']
            segments=[s for phase in row['phases'] for s in phase['segments']]
        return dict(slot=slot['id'],start=start,path=[(s['part_id'],min(s['from_m'],s['to_m']),max(s['from_m'],s['to_m'])) for s in segments],
            part=slot['part_id'],lo=slot['centre_m']-half,hi=slot['centre_m']+half,movement_id=key)
    for v,row in initial.items():
        key=first[v]['movement_id'];slot=by_slot[row['slot_id']];current[v]=option(v,slot,key);options[v]=[current[v]]
        if key.startswith('initial-terminal:'):continue
        info=lib.index[key]
        for candidate in by_destination[row['vehicle_class'],info['to_endpoint']]:
            s=by_slot[candidate['from_slot']]
            if s['id'] in used:continue
            if plan['setup_s']+candidate['planning_seconds']>first[v]['scheduled_departure_s']:continue
            options[v].append(option(v,s,candidate['id']))
    selected,changes=improve_positions(current,options)
    for v,row in selected.items():
        initial[v]['slot_id']=row['slot'];first[v]['movement_id']=row['movement_id']
    for name in ('trips.parquet','requested_trips.parquet','initial_position_candidates.json'):shutil.copyfile(fleet/name,output/name)
    # Keep every requested trip and every vehicle-to-trip link exactly fixed.
    plan['initial_parking_corrections']=changes;plan['ready_for_simulation']=False
    for v,a in first.items():
        key=a['movement_id']
        if not key.startswith('initial-terminal:'):a['nominal_ready_s']=plan['setup_s']+lib.index[key]['planning_seconds']
    (output/'fleet_plan.json').write_text(json.dumps(plan,indent=2))
    report=dict(changes=changes,fleet_size=plan['fleet_size'],requested_trips=plan['requested_trips'],
        vehicle_trip_links_unchanged=True,timetable_unchanged=True,
        remaining_potential_obstructions=sum(obstruction(a,b)>0 for v,a in selected.items() for w,b in selected.items() if v!=w),
        limitation='Minimizes initial exit obstructions; actual movement timing and contention still require the physical run')
    (output/'initial_exit_order.json').write_text(json.dumps(report,indent=2));print(json.dumps(report,indent=2),flush=True)


if __name__=='__main__':
    p=argparse.ArgumentParser()
    for arg in ('fleet','timings','output-dir'):p.add_argument('--'+arg,type=Path,required=True)
    a=p.parse_args();build(a.fleet,a.timings,a.output_dir)
