"""Measure actual stationary terminal/yard time, not nominal assignment gaps."""
from collections import defaultdict

def stationary_intervals(engine,start,end):
    by_vehicle=defaultdict(list)
    for v,a,b,route,motion in engine.trajectories:
        by_vehicle[v].append((a,b,route))
    rows=[]
    for v,initial in engine.initial_positions.items():
        previous=start;position=initial
        for a,b,route in sorted(by_vehicle[v],key=lambda x:x[0]):
            if a>end:break
            if a>previous+1e-6:
                rows.append(dict(vehicle_id=v,start_s=previous,end_s=a,position=position))
            previous=b;position=route.end
        if previous<end-1e-6:
            rows.append(dict(vehicle_id=v,start_s=previous,end_s=end,position=position))
    return rows

def audit_storage(sim):
    e=sim.engine;locations=[]
    for station in ['8av','canarsie']:
        for berth in [1,2]:
            s=sim.paths[f'{station}_arrive_berth{berth}']['phases'][-1]['segments'][-1]
            locations.append((s['part_id'],s['to_m'],station,f'berth{berth}'))
    locations.extend((s['part_id'],s['centre_m'],'yard',s['slot_id']) for s in sim.slots)
    departures=defaultdict(list)
    for m in e.moves:
        if m['label'].startswith('service:') and m['label'].endswith(':0'):
            departures[m['vehicle_id']].append(m['motion_start_s'])
    rows=[]
    for row in stationary_intervals(e,sim.fleet['initial_setup_utc_s'],sim.cutoff):
        part,x=row.pop('position')
        location=next(((kind,name) for p,y,kind,name in locations if p==part and abs(x-y)<1e-4),None)
        if location is None:continue
        future=any(t>=row['end_s']-1e-6 for t in departures[row['vehicle_id']])
        prior=any(t<=row['start_s']+1e-6 for t in departures[row['vehicle_id']])
        phase=('between_trips' if prior else 'before_first_trip') if future else 'after_final_trip'
        rows.append(dict(row,part_id=part,centre_m=x,location=location[0],position_name=location[1],
            duration_s=row['end_s']-row['start_s'],phase=phase,
            scored_overlap_s=max(0,min(row['end_s'],sim.end)-max(row['start_s'],sim.start))))
    active=[r for r in rows if r['phase']!='after_final_trip' and r['scored_overlap_s']>0]
    terminals=[r for r in active if r['location'] in ['8av','canarsie']]
    storage=[]
    for v,duties in sim.duties.items():
        for a,b in zip(duties,duties[1:]):
            if a['destination']!='L29' or b['departure_utc_s']-a['arrival_utc_s']<=1000:continue
            ar=sim.records.get(a['instance_id'],{}).get('arrival_s')
            dep=sim.records.get(b['instance_id'],{}).get('departure_s')
            if ar is None or dep is None or dep<=sim.start or ar>=sim.end:continue
            yard_seconds=sum(max(0,min(r['end_s'],dep)-max(r['start_s'],ar)) for r in rows
                if r['vehicle_id']==v and r['location']=='yard')
            storage.append(dict(vehicle_id=v,previous_instance=a['instance_id'],next_instance=b['instance_id'],
                planned_gap_s=b['departure_utc_s']-a['arrival_utc_s'],actual_gap_s=dep-ar,
                observed_yard_wait_s=yard_seconds,parked_in_numbered_yard_slot=yard_seconds>0))
    summary=dict(
        max_active_terminal_wait_s={loc:max((r['duration_s'] for r in terminals if r['location']==loc),default=0.) for loc in ['8av','canarsie']},
        active_terminal_waits_over_30_minutes=sum(r['duration_s']>1800 for r in terminals),
        active_terminal_waits_over_one_hour=sum(r['duration_s']>3600 for r in terminals),
        long_canarsie_gaps_checked=len(storage),long_canarsie_gaps_with_observed_yard_storage=sum(r['parked_in_numbered_yard_slot'] for r in storage),
        boundary_terminal_holds_over_30_minutes=sum(r['location'] in ['8av','canarsie'] and r['phase']=='after_final_trip' and r['duration_s']>1800 for r in rows),
        scope='Full wait durations overlapping the scored day, while a later passenger duty remains in the run. Setup/warm-up-only and after-final-trip holds are reported separately, not counted as normal between-trip waits.')
    return summary,rows,storage
