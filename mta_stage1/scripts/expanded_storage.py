"""Explicit parking intervals between fixed vehicle duties.

This is a nominal plan. Entry and exit paths still execute under the common
physical protection engine; delays cannot teleport a train or free its space.
"""
import argparse
from collections import defaultdict,Counter
import json
import math
from pathlib import Path
import pyarrow.parquet as pq


def available(calendar,slot,start,end,blocked=None):
    if start>end:return False
    if not all(end<=a or start>=b for a,b,_ in calendar.get(slot,())):return False
    if blocked and not all(end<=a or start>=b for a,b,_ in blocked.get(slot,())):return False
    return True


def access_clear(calendar,blocking_slots,win_start,win_end):
    for b_slot in blocking_slots:
        if not all(win_end<=a or win_start>=b for a,b,_ in calendar.get(b_slot,())):
            return False
    return True


def reserve(calendar,slot,start,end,vehicle,blocked=None):
    if not available(calendar,slot,start,end,blocked=blocked):raise ValueError('Overlapping parking reservations')
    calendar.setdefault(slot,[]).append((start,end,vehicle))


def reserve_access(blocked,blocking_slots,win_start,win_end,vehicle):
    for b_slot in blocking_slots:
        blocked.setdefault(b_slot,[]).append((win_start,win_end,vehicle))


def load_movement_blockers(fleet,timings,moves):
    """Map each lay_up/put_in movement id to other storage slots physically along its path."""
    slots=json.loads((fleet/'initial_position_candidates.json').read_text())
    by_part=defaultdict(list)
    for s in slots:
        if not s['id'].startswith('initial-terminal:'):
            by_part[s['part_id']].append(s)
    manifest=json.loads((timings/'manifest.json').read_text())
    source=Path(manifest['source_directory'])
    by_id={m['id']:m for m in moves if m['kind'] in ('lay_up','put_in')}
    blockers={}
    for fname in sorted({m['file'] for m in by_id.values()}):
        for r in json.loads((source/fname).read_text()):
            info=by_id.get(r['id'])
            if info is None:continue
            own_slot=info['from_slot'] if info['kind']=='put_in' else info['to_slot']
            hit=set()
            for phase in r['phases']:
                for seg in phase['segments']:
                    lo,hi=sorted((seg['from_m'],seg['to_m']))
                    for s in by_part.get(seg['part_id'],()):
                        if s['id']!=own_slot and min(hi,s['protected_to_m'])>max(lo,s['protected_from_m'])+1e-6:
                            hit.add(s['id'])
            if hit:
                blockers[r['id']]=tuple(sorted(hit))
    return blockers


def interval_clearance(intervals,start,end):
    best=math.inf
    for a,b,_ in intervals:
        gap=(a-end) if end<=a else (start-b)
        if gap<best:best=gap
    return best


def storage_options(entries,exits,calendar,*,arrival_s,departure_s,movement_blockers=None,blocked=None):
    options=[]
    for entry in entries:
        slot=entry['to_slot'];exit=exits.get(slot)
        if exit is None:continue
        start=arrival_s+entry['planning_seconds'];end=departure_s-exit['planning_seconds']
        if not available(calendar,slot,start,end,blocked=blocked):continue
        clearance=interval_clearance(calendar.get(slot,()),start,end)
        if blocked:
            clearance=min(clearance,interval_clearance(blocked.get(slot,()),start,end))
        if movement_blockers:
            e_blk=movement_blockers.get(entry['id'],())
            x_blk=movement_blockers.get(exit['id'],())
            if not access_clear(calendar,e_blk,arrival_s,start):continue
            if not access_clear(calendar,x_blk,end,departure_s):continue
            for b_slot in e_blk:
                clearance=min(clearance,interval_clearance(calendar.get(b_slot,()),arrival_s,start))
            for b_slot in x_blk:
                clearance=min(clearance,interval_clearance(calendar.get(b_slot,()),end,departure_s))
        tier=0 if clearance>=7200 else (1 if clearance>=3600 else (2 if clearance>=1800 else 3))
        options.append(dict(slot_id=slot,park_start_s=start,park_end_s=end,entry_id=entry['id'],exit_id=exit['id'],
                            movement_seconds=entry['planning_seconds']+exit['planning_seconds'],
                            access_obstructions=entry.get('access_obstructions',0),
                            _tier=tier,_exit_score=exit['planning_seconds']+0.25*entry['planning_seconds'],
                            _clearance=min(clearance,86400.)))
    options.sort(key=lambda r:(r['access_obstructions'],r['_tier'],r['_exit_score'],r['movement_seconds'],-r['_clearance'],r['slot_id']))
    for r in options:
        r.pop('_tier',None);r.pop('_exit_score',None);r.pop('_clearance',None)
    return options


def build(fleet,timings,output):
    output.mkdir(parents=True,exist_ok=False)
    plan=json.loads((fleet/'fleet_plan.json').read_text())
    trips={t['id']:t for t in pq.read_table(fleet/'requested_trips.parquet').to_pylist()}
    moves=pq.read_table(timings/'timings.parquet').to_pylist();by_id={m['id']:m for m in moves}
    movement_blockers=load_movement_blockers(fleet,timings,moves)
    entries=defaultdict(list);exits=defaultdict(dict)
    for m in moves:
        if m['kind']=='lay_up':entries[m['vehicle_class'],m['from_endpoint']].append(m)
        elif m['kind']=='put_in':exits[m['vehicle_class'],m['to_endpoint']][m['from_slot']]=m
    calendar={};blocked={};by_vehicle=defaultdict(list);initial={v['vehicle_id']:v for v in plan['initial_vehicles']}
    for a in plan['assignments']:by_vehicle[a['vehicle_id']].append(a)
    for vehicle,duties in by_vehicle.items():
        start=initial[vehicle];first=duties[0]
        if start['slot_id'].startswith('initial-terminal:'):continue
        movement=by_id[first['movement_id']]
        park_end=first['scheduled_departure_s']-movement['planning_seconds']
        reserve(calendar,start['slot_id'],plan['setup_s'],park_end,vehicle)
        reserve_access(blocked,movement_blockers.get(first['movement_id'],()),park_end,first['scheduled_departure_s'],vehicle)
    # Give short, geographically constrained gaps their scarce positions first.
    # A long break can usually reach more yards; reserving all the nearest
    # positions for long breaks first can create avoidable capacity failures.
    gaps=[]
    for vehicle,duties in by_vehicle.items():
        for a,b in zip(duties,duties[1:]):
            ta=trips[a['trip_id']];tb=trips[b['trip_id']]
            incoming=entries[ta['vehicle_class'],ta['destination']];outgoing=exits[tb['vehicle_class'],tb['origin']]
            count=sum(ta['arrival_s']+m['planning_seconds']<=tb['departure_s']-outgoing[m['to_slot']]['planning_seconds']
                      for m in incoming if m['to_slot'] in outgoing)
            gaps.append((count,b['scheduled_departure_s']-a['scheduled_arrival_s'],vehicle,a,b))
    rows=[];unavailable=[]
    for count,gap,vehicle,previous,next_trip in sorted(gaps,key=lambda r:(r[0],-r[1],r[2],r[4]['trip_id'])):
        a=trips[previous['trip_id']];b=trips[next_trip['trip_id']]
        incoming=entries[a['vehicle_class'],a['destination']];outgoing=exits[b['vehicle_class'],b['origin']]
        options=storage_options(incoming,outgoing,calendar,arrival_s=a['arrival_s'],departure_s=b['departure_s'],
                                movement_blockers=movement_blockers,blocked=blocked)
        row=dict(vehicle_id=vehicle,previous_trip_id=a['id'],next_trip_id=b['id'],gap_s=gap)
        if options:
            choice=options[0]
            reserve(calendar,choice['slot_id'],choice['park_start_s'],choice['park_end_s'],vehicle,blocked=blocked)
            reserve_access(blocked,movement_blockers.get(choice['entry_id'],()),a['arrival_s'],choice['park_start_s'],vehicle)
            reserve_access(blocked,movement_blockers.get(choice['exit_id'],()),choice['park_end_s'],b['departure_s'],vehicle)
            row.update(mode='via_storage',**choice)
        else:
            row.update(mode='direct',movement_id=next_trip['movement_id'])
            possible=storage_options(incoming,outgoing,{},arrival_s=a['arrival_s'],departure_s=b['departure_s'])
            if possible:unavailable.append(dict(row,reason='No free access-clear compatible position during nominal parking interval'))
        rows.append(row)
    final=[]
    for vehicle,duties in sorted(by_vehicle.items(),key=lambda pair:(pair[1][-1]['scheduled_arrival_s'],pair[0])):
        last=trips[duties[-1]['trip_id']];options=[]
        for m in entries[last['vehicle_class'],last['destination']]:
            start=last['arrival_s']+m['planning_seconds']
            e_blk=movement_blockers.get(m['id'],())
            if (available(calendar,m['to_slot'],start,math.inf,blocked=blocked)
                    and access_clear(calendar,e_blk,last['arrival_s'],start)):
                clearance=interval_clearance(calendar.get(m['to_slot'],()),start,math.inf)
                if blocked:clearance=min(clearance,interval_clearance(blocked.get(m['to_slot'],()),start,math.inf))
                for b_slot in e_blk:clearance=min(clearance,interval_clearance(calendar.get(b_slot,()),last['arrival_s'],start))
                tier=0 if clearance>=7200 else (1 if clearance>=3600 else (2 if clearance>=1800 else 3))
                options.append((m.get('access_obstructions',0),tier,m['planning_seconds'],-min(clearance,86400.),m['to_slot'],m))
        if options:
            _,_,_,_,slot,m=min(options);start=last['arrival_s']+m['planning_seconds']
            reserve(calendar,slot,start,math.inf,vehicle,blocked=blocked)
            reserve_access(blocked,movement_blockers.get(m['id'],()),last['arrival_s'],start,vehicle)
            final.append(dict(vehicle_id=vehicle,previous_trip_id=last['id'],mode='storage',slot_id=slot,entry_id=m['id'],park_start_s=start))
        else:final.append(dict(vehicle_id=vehicle,previous_trip_id=last['id'],mode='unresolved',reason='No final access-clear compatible storage interval'))
    report=dict(fleet_size=plan['fleet_size'],between_trip_counts=dict(Counter(r['mode'] for r in rows)),
        occupied_storage_failures=len(unavailable),final_counts=dict(Counter(r['mode'] for r in final)),
        access_clearance_enforced=True,
        longest_direct_gaps=sorted((r for r in rows if r['mode']=='direct'),key=lambda r:-r['gap_s'])[:30],
        physical_feasibility_verified=False,ready=False,
        limitation='Nominal parking intervals with whole-track access clearance; actual delays and final berth retention still require execution')
    (output/'between_trips.json').write_text(json.dumps(rows,indent=2))
    (output/'final_storage.json').write_text(json.dumps(final,indent=2))
    (output/'parking_calendar.json').write_text(json.dumps({k:[[a,None if math.isinf(b) else b,v] for a,b,v in rows] for k,rows in calendar.items()},indent=2))
    (output/'unavailable.json').write_text(json.dumps(unavailable,indent=2))
    (output/'report.json').write_text(json.dumps(report,indent=2));print(json.dumps({k:v for k,v in report.items() if k!='longest_direct_gaps'},indent=2))


if __name__=='__main__':
    p=argparse.ArgumentParser()
    for arg in ('fleet','timings','output-dir'):p.add_argument('--'+arg,required=True,type=Path)
    a=p.parse_args();build(a.fleet,a.timings,a.output_dir)
