"""Read-only instrumentation and small fixtures for the existing terminal rules."""
from pathlib import Path
from collections import defaultdict
from datetime import datetime
from zoneinfo import ZoneInfo
import argparse,copy,csv,hashlib,json
import pyarrow.parquet as pq
from physical_core import Task,Motion,Route
from run_physical_baseline import LBaseline

ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'terminal_demonstration'

def save(name,value):
    OUT.mkdir(exist_ok=True)
    (OUT/name).write_text(json.dumps(value,indent=2)+'\n')

def observe(engine,labels=None,start=float('-inf'),end=float('inf')):
    """Observe after ordinary dispatch; never call permit checks or change events."""
    original=engine.dispatch;history=[];last={}
    def traced():
        original()
        if not start<=engine.now<=end:return
        current={}
        for vehicle,(task,age) in engine.pending.items():
            if task.earliest>engine.now+1e-8 or (labels is not None and task.label not in labels):continue
            choices=[]
            for choice,routes in enumerate(engine.pending_routes[vehicle]):
                owners=defaultdict(list)
                for resource in set().union(*(r.resources for r in routes)):
                    owner=engine.p.owner.get(resource)
                    if owner is not None and owner!=vehicle:owners[owner].append(list(resource))
                choices.append(dict(choice=choice,blocked_by={v:sorted(rs) for v,rs in sorted(owners.items())},
                    held_for_preference=task.preferred_choice is not None and choice!=task.preferred_choice
                        and engine.now<engine.preferred_wait_until.get(vehicle,engine.now)-1e-8))
            key=(vehicle,task.label)
            current[key]=dict(earliest_s=task.earliest,preferred_choice=task.preferred_choice,choices=choices)
        for key in sorted(set(last)|set(current)):
            if last.get(key)!=current.get(key):
                history.append(dict(time_s=engine.now,vehicle_id=key[0],label=key[1],state=current.get(key)))
        last.clear();last.update(current)
    engine.dispatch=traced
    return history

def fixture():
    sim=LBaseline();e=sim.engine;e.now=0.;e.p.now=0.
    return sim

def audit(e):
    result=e.audit();result.update(e.check_body_coverage(.5))
    assert not result['occupancy_errors'] and not result['unprotected_body_samples'] and not result['motion_bounds_errors']
    assert not e.pending
    return result

def single_train(berth):
    sim=fixture();e=sim.engine;trace=observe(e)
    incoming=copy.deepcopy(sim.paths[f'8av_arrive_berth{berth}']['phases'])
    outgoing=copy.deepcopy(sim.paths[f'8av_depart_berth{berth}']['phases'])
    def program():
        yield Task('A:arrive',[incoming],0,target=60)
        yield Task('A:depart',[outgoing],180,target=270)
    e.add('A',program(),*Route(incoming[0]['segments'],e.p).start);e.run(400)
    arrival,departure=e.moves
    return dict(case=f'single_platform_{berth}',platform=berth,scheduled_arrival_s=60,
        scheduled_departure_s=180,scheduled_outgoing_arrival_s=270,
        minimum_incoming_motion_s=Motion(incoming[0]['segments']).duration,
        minimum_outgoing_motion_s=Motion(outgoing[0]['segments']).duration,
        arrival_s=arrival['end_s'],arrival_late_s=max(0,arrival['end_s']-60),
        preparation_complete_s=arrival['end_s']+120,departure_s=departure['motion_start_s'],
        departure_late_s=max(0,departure['motion_start_s']-180),outgoing_arrival_s=departure['end_s'],
        outgoing_late_s=max(0,departure['end_s']-270),
        arrival_blocked_s=e.waits[0]['wait_s'],departure_blocked_s=e.waits[1]['wait_s'],
        moves=e.moves,blocked_states=trace,audit=audit(e))

def two_trains(departing_berth):
    sim=fixture();e=sim.engine;trace=observe(e)
    dep=copy.deepcopy(sim.paths[f'8av_depart_berth{departing_berth}']['phases'])
    dep[0]['pause_before_s']=0 # A completed its preparation before fixture time zero.
    inc=copy.deepcopy(sim.paths['8av_arrive_berth2']['phases'])
    def a():
        yield Task('A:depart',[dep],0,target=90)
        yield Task('A:continue',[[dict(segments=[sim.normal('L02S','L03S')])]],e.now+10)
    def b():
        yield Task('B:arrive',[inc],0,target=60)
        yield Task('B:depart',[copy.deepcopy(sim.paths['8av_depart_berth2']['phases'])],180,target=270)
    e.add('A',a(),*Route(dep[0]['segments'],e.p).start)
    e.add('B',b(),*Route(inc[0]['segments'],e.p).start);e.run(600)
    incoming=next(m for m in e.moves if m['label']=='B:arrive')
    wait=next(w for w in e.waits if w['label']=='B:arrive')
    blockers=sorted({v for r in trace if r['label']=='B:arrive' and r['state']
        for c in r['state']['choices'] for v in c['blocked_by']})
    return dict(case=f'two_departing_platform_{departing_berth}',incoming_platform=2,
        initial_state='A ready at 8 Av; B ready at 6 Av. Both request movement at time zero. A continues past 6 Av instead of parking there.',
        incoming_wait_s=wait['wait_s'],incoming_arrival_s=incoming['end_s'],
        incoming_delay_s=max(0,incoming['end_s']-60),blocking_vehicles=blockers,
        moves=e.moves,blocked_states=trace,audit=audit(e))

def clock(seconds):return datetime.fromtimestamp(seconds,ZoneInfo('America/New_York')).strftime('%H:%M:%S.%f')[:-3]

def busy_sequence():
    sim=LBaseline();e=sim.engine
    # Busiest clock hour by scheduled 8 Av arrivals on the scored day; deterministic earliest tie.
    counts=defaultdict(int)
    for d in sim.all_requested:
        if d['destination']=='L01':counts[int((d['arrival_utc_s']-sim.start)//3600)]+=1
    hour=min(counts,key=lambda h:(-counts[h],h));start=sim.start+hour*3600;end=start+3600
    by_id={d['instance_id']:d for ds in sim.duties.values() for d in ds};labels={}
    for d in by_id.values():
        if d['destination']=='L01':labels[f"service:{d['instance_id']}:{len(sim.times[d['source_trip_id']])-2}"]=(d,'arrival')
        if d['origin']=='L01':labels[f"service:{d['instance_id']}:0"]=(d,'departure')
    trace=observe(e,set(labels),start-900,end+900)
    # Replay the full physical fleet and all prior service, not an empty peak-hour terminal.
    for vehicle,r in sorted(sim.initial.items()):e.add(vehicle,sim.program(vehicle),r['part_id'],r['centre_m'])
    e.run(end+900)
    # Reconstruct the boundary afterward. Pausing Engine.run midway would insert
    # an extra dispatch/partial motion step and would not be a passive observer.
    boundary_time=start-900
    boundary=[]
    for v in sim.initial:
        future=next((m for m in e.moves if m['vehicle_id']==v and m['start_s']>=boundary_time),None)
        boundary.append(dict(vehicle_id=v,position=list(e.position_at(v,boundary_time)),
            moving_labels=[m['label'] for m in e.moves if m['vehicle_id']==v and m['start_s']<=boundary_time<m['end_s']],
            next_movement=future))
    old=pq.read_table(ROOT/'physical_results/base_10mph_24h/movements.parquet').to_pylist()
    # Compare through the entire selected hour and its lead-in. The final
    # fifteen-minute tail is for context, not a new service cutoff experiment.
    expected=[r for r in old if r['start_s']<end]
    observed=[r for r in e.moves if r['start_s']<end]
    differences=[dict(index=i,before=a,after=b) for i,(a,b) in enumerate(zip(expected,observed)) if a!=b]
    save('observation_check.json',dict(expected=len(expected),observed=len(observed),differences=differences[:10]))
    assert observed==expected,'Observation changed the existing baseline movement trace'
    waits={(r['vehicle_id'],r['label']):r for r in e.waits}
    previous_arrival={};rows=[]
    for m in e.moves:
        if m['label'] not in labels:continue
        d,kind=labels[m['label']];st=sim.times[d['source_trip_id']];epoch=d['service_epoch_utc_s']
        if kind=='arrival':
            berth=m['choice']+1;name=f'8av_arrive_berth{berth}'
            scheduled_start=epoch+st[-2]['departure_s'];scheduled_end=d['arrival_utc_s']
            ready=scheduled_start;previous_arrival[m['vehicle_id']]=(m['end_s'],berth)
        else:
            prev=previous_arrival.get(m['vehicle_id']);assert prev is not None
            ready=prev[0]+120;berth=prev[1];name=f'8av_depart_berth{berth}'
            scheduled_start=d['departure_utc_s'];scheduled_end=epoch+st[1]['arrival_s']
        if not start<=(d['arrival_utc_s'] if kind=='arrival' else d['departure_utc_s'])<end:continue
        w=waits[(m['vehicle_id'],m['label'])]
        minimum=sum(Motion(p['segments']).duration for p in sim.paths[name]['phases'])
        states=[r for r in trace if r['vehicle_id']==m['vehicle_id'] and r['label']==m['label'] and r['state']]
        row=dict(kind=kind,vehicle_id=m['vehicle_id'],instance_id=d['instance_id'],label=m['label'],platform=berth,
            path=name,scheduled_start_s=scheduled_start,actual_start_s=m['motion_start_s'],
            scheduled_end_s=scheduled_end,actual_end_s=m['end_s'],
            start_late_s=max(0,m['motion_start_s']-scheduled_start),end_late_s=max(0,m['end_s']-scheduled_end),
            preparation_complete_s=ready if kind=='departure' else None,
            eligible_s=w['requested_s'],blocked_s=w['wait_s'],
            minimum_motion_s=minimum,actual_motion_s=m['end_s']-m['motion_start_s'],
            route_shortfall_s=max(0,minimum-(scheduled_end-scheduled_start)),
            planned_platform=sim.eight_av_choices.get(d['instance_id'],berth-1)+1 if kind=='arrival' else None,
            blocking_vehicles=sorted({v for r in states for c in r['state']['choices'] for v in c['blocked_by']}))
        # Exact signed identity: inherited/readiness + dispatch wait + travel minus allowance.
        row['before_dispatch_late_s']=w['requested_s']-scheduled_start
        row['motion_minus_schedule_s']=row['actual_motion_s']-(scheduled_end-scheduled_start)
        assert abs((row['before_dispatch_late_s']+row['blocked_s']+row['motion_minus_schedule_s'])-(m['end_s']-scheduled_end))<1e-5
        rows.append(row)
    rows.sort(key=lambda r:(r['scheduled_start_s'],r['kind']))
    result=dict(profile='base_10mph',scheduled_hour_local=f'{hour:02d}:00–{hour+1:02d}:00',
        start_s=start,end_s=end,scoring_date='2026-11-16',fleet_size=len(sim.initial),
        warmup='Full existing setup and Sunday service, then Monday up to the selected hour; full-day duties retained past this demonstration.',
        observed_trace_matches_existing_baseline=True,compared_movements=len(observed),
        boundary_time_s=start-900,boundary_state=boundary,rows=rows,blocked_states=trace,
        audit=e.audit())
    assert not result['audit']['occupancy_errors']
    save('busy_sequence.json',result)
    with (OUT/'busy_sequence.csv').open('w',newline='') as f:
        writer=csv.DictWriter(f,fieldnames=list(rows[0]));writer.writeheader();writer.writerows(rows)
    return result

def main():
    parser=argparse.ArgumentParser();parser.add_argument('--busy',action='store_true');args=parser.parse_args()
    baseline_hashes=json.loads((ROOT/'physical_results/base_10mph_24h/inputs_sha256.json').read_text())
    changed=[name for name,digest in baseline_hashes.items() if hashlib.sha256((ROOT/name).read_bytes()).hexdigest()!=digest]
    assert not changed,changed
    save('baseline_input_check.json',dict(files_checked=len(baseline_hashes),changed_files=changed))
    results=[single_train(i) for i in [1,2]]+[two_trains(i) for i in [1,2]]
    save('small_cases.json',results)
    print(json.dumps([{k:v for k,v in r.items() if k not in ['moves','blocked_states','audit']} for r in results],indent=2),flush=True)
    if args.busy:
        busy=busy_sequence();print(json.dumps({k:v for k,v in busy.items() if k not in ['rows','blocked_states','boundary_state','audit']},indent=2),flush=True)
    files=[ROOT/'scripts'/n for n in ['terminal_demonstration.py','physical_core.py','rolling_motion.py','run_physical_baseline.py','terminal_coordination.py','platform_plan.py']]
    save('code_sha256.json',{str(f.relative_to(ROOT)):hashlib.sha256(f.read_bytes()).hexdigest() for f in files})

if __name__=='__main__':main()
