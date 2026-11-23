"""Geometry-supported research movements and a fixed November fleet.

Permissions and dispatch rules here are explicit simulation assumptions, not NYCT rules.
No train dynamics, passenger simulation or on-time performance is claimed.
"""
from pathlib import Path
from collections import defaultdict,Counter
from datetime import date,timedelta
import math,json,copy
import shapely
from shapely.geometry import Point
import pyarrow.parquet as pq
from integrate_supplement import save,dump
from data_core import active_services,service_epoch,trip_key

ROOT=Path(__file__).resolve().parents[1]
FT=1200/3937
CROSSOVER_BASE=4.4704
CROSSOVER_COMPARISON=6.7056

def fleet_preference(vehicle,origin):
    # 8 Av has no modeled routine path for putting an arriving service train
    # into storage. Reuse its oldest eligible arrival so a newer arrival cannot
    # repeatedly take its departures. Canarsie retains recent-arrival reuse:
    # surplus trains there can use the explicitly modeled yard movements.
    order=vehicle['time'] if origin=='L01' else -vehicle['time']
    return (0 if vehicle['end']==origin else 1,order,vehicle['vehicle_index'])

def set_crossover_speed(movement,speed):
    movement=copy.deepcopy(movement)
    for phase in movement['phases']:
        for s in phase['segments']:
            roles=s['speed_restriction_roles']
            s['speed_cap_m_s']=min([20.0]+([speed] if 'crossover' in roles else [])+([5.0] if 'storage' in roles else []))
    movement['crossover_speed_m_s']=speed
    movement['planning_seconds']=math.ceil(sum(phase_motion_seconds(p['segments'])+10+p['pause_before_s'] for p in movement['phases']))
    return movement

def phase_motion_seconds(segments,acceleration=1.0,braking=1.1):
    """Rest-to-rest time bound with continuous speed across track-piece seams."""
    if not segments:return 0.0
    speeds=[0.0]+[min(a['speed_cap_m_s'],b['speed_cap_m_s']) for a,b in zip(segments,segments[1:])]+[0.0]
    for i,s in enumerate(segments):speeds[i+1]=min(speeds[i+1],math.sqrt(speeds[i]**2+2*acceleration*s['length_m']))
    for i in range(len(segments)-1,-1,-1):speeds[i]=min(speeds[i],math.sqrt(speeds[i+1]**2+2*braking*segments[i]['length_m']))
    total=0.0
    for i,s in enumerate(segments):
        a,b=speeds[i],speeds[i+1];d=s['length_m']
        peak=min(s['speed_cap_m_s'],math.sqrt((2*acceleration*braking*d+braking*a*a+acceleration*b*b)/(acceleration+braking)))
        distance_accel=(peak*peak-a*a)/(2*acceleration);distance_brake=(peak*peak-b*b)/(2*braking)
        total+=(peak-a)/acceleration+(peak-b)/braking+max(0,d-distance_accel-distance_brake)/peak
    return total

def build(out=ROOT/'data'):
    read=lambda n:pq.read_table(out/(n+'.parquet')).to_pylist()
    parts={r['part_id']:r for r in read('l_track_parts')}
    geom={k:shapely.force_2d(shapely.from_wkb(r['wkb_native'])) for k,r in parts.items()}
    length={k:r['length_m'] for k,r in parts.items()}
    q1='BMT-Q-1::part0';q2='BMT-Q-2::part0';store='BMT-Q-3/4::part1';stub='BMT-Q-3/4::part0';y3='BMT-AY-Y3::part0'
    platforms={r['platform_id']:r for r in read('l_review_platforms')}
    centres={(r['station_id'],r['physical_route_id']+'::part0'):r['centre_m'] for r in platforms.values()}
    def point(part,offset):return geom[part].interpolate(offset/FT)
    def offset(part,p):return geom[part].project(p)*FT
    def seg(part,a,b):
        assert -.001<=min(a,b)<=max(a,b)<=length[part]+.001,(part,a,b)
        a=min(length[part],max(0.0,a));b=min(length[part],max(0.0,b))
        return dict(part_id=part,from_m=a,to_m=b,length_m=abs(b-a))
    def connection(short):
        part=next(k for k in parts if k.startswith(short+'::'))
        return part,length[part]
    def contact(conn,side,target):
        p=point(conn,0 if side=='start' else length[conn])
        assert p.distance(geom[target])*FT<=.25,(conn,side,target)
        return offset(target,p)
    paths={}
    def path(name,phases,description):
        normalized=[]
        for phase in phases:
            segments=[];position=0.0;placed=[];slow=[]
            for s in phase['segments']:
                if s['length_m']<=1e-7:continue
                placed.append((position,position+s['length_m'],s))
                if s['part_id'] not in [q1,q2]:
                    role='crossover' if '_Q' in s['part_id'] or '-Q-Q' in s['part_id'] else 'storage'
                    slow.append((position-77.5,position+s['length_m']+77.5,role))
                position+=s['length_m']
            for start,end,s in placed:
                cuts=sorted({start,end}|{x for lo,hi,_ in slow for x in [lo,hi] if start<x<end})
                direction=1 if s['to_m']>s['from_m'] else -1
                for a,b in zip(cuts,cuts[1:]):
                    piece=seg(s['part_id'],s['from_m']+direction*(a-start),s['from_m']+direction*(b-start))
                    if piece['length_m']<1e-7:continue
                    roles=sorted({role for x,y,role in slow if x<=(a+b)/2<=y})
                    piece['speed_restriction_roles']=roles
                    piece['speed_cap_m_s']=min([20.0]+([CROSSOVER_BASE] if 'crossover' in roles else [])+([5.0] if 'storage' in roles else []))
                    segments.append(piece)
            for a,b in zip(segments,segments[1:]):
                assert point(a['part_id'],a['to_m']).distance(point(b['part_id'],b['from_m']))*FT<=.25,(name,a,b)
                # Reject an instantaneous reversal at a track junction.
                da=1 if a['to_m']>a['from_m'] else -1;db=1 if b['to_m']>b['from_m'] else -1
                pa=point(a['part_id'],a['to_m']-da*min(1,a['length_m']))
                join_a=point(a['part_id'],a['to_m']);join_b=point(b['part_id'],b['from_m'])
                pb=point(b['part_id'],b['from_m']+db*min(1,b['length_m']))
                va=(join_a.x-pa.x,join_a.y-pa.y);vb=(pb.x-join_b.x,pb.y-join_b.y)
                assert va[0]*vb[0]+va[1]*vb[1]>=-1e-6,(name,'sharp reversal at junction',a,b)
            normalized.append(dict(segments=segments,reverse_before=phase.get('reverse_before',False),
                pause_before_s=phase.get('pause_before_s',0)))
        for a,b in zip(normalized,normalized[1:]):
            x,y=a['segments'][-1],b['segments'][0]
            assert x['part_id']==y['part_id'] and abs(x['to_m']-y['from_m'])<1e-6
        distance=sum(s['length_m'] for p in normalized for s in p['segments'])
        paths[name]=dict(movement_id=name,description=description,phases=normalized,length_m=distance,
            coordinate_reference='train centre; offsets in metres along the named native track part',
            source_geometry='l_track_parts.parquet; EPSG:2263 US survey feet converted by 1200/3937',
            permission_basis='declared_research_assumption_on_existing_track_geometry',
            allowed_in_L_research_model=True,verified_NYCT_permission=False,
            crossover_speed_m_s=CROSSOVER_BASE,storage_speed_m_s=5.0,
            planning_seconds=math.ceil(sum(phase_motion_seconds(p['segments'])+10+p['pause_before_s'] for p in normalized)))
        return name
    def phase(segments,reverse=False,pause=0):return dict(segments=segments,reverse_before=reverse,pause_before_s=pause)
    c11,_=connection('BMT-Q-Q11A_Q11B_s115');c13,_=connection('BMT-Q-Q13B_Q13A_s115')
    c17,_=connection('BMT-Q-Q17B_Q17A_s115');cm,_=connection('BMT-Q-Q317B_Q317A_s128')
    c841,_=connection('BMT-Q-Q841A_Q841B_N138');c843,_=connection('BMT-Q-Q843B_Q843A_N138')
    cyin,_=connection('BMT-AY-Q821A_Q821B');cyout,_=connection('BMT-AY-Q823B_Q823A')
    a1=centres[('L01',q1)];a2=centres[('L01',q2)];c1=centres[('L29',q1)];c2=centres[('L29',q2)]
    m1=centres[('L17',q1)];m2=centres[('L17',q2)];e2=centres[('L28',q2)]
    # Terminal paths extend to the adjacent station so a train actually clears the crossover.
    av1=centres[('L02',q1)];av2=centres[('L02',q2)];east1=centres[('L28',q1)]
    path('8av_arrive_berth1',[phase([seg(q2,av2,contact(c13,'end',q2)),seg(c13,length[c13],0),seg(q1,contact(c13,'start',q1),a1)])],'Northbound arrival crosses into physical berth 1 before stopping.')
    path('8av_arrive_berth2',[phase([seg(q2,av2,a2)])],'Northbound arrival stays on track 2.')
    path('8av_depart_berth1',[phase([seg(q1,a1,av1)],True,120)],'Reverse at berth 1, then depart on track 1.')
    path('8av_depart_berth2',[phase([seg(q2,a2,contact(c11,'start',q2)),seg(c11,0,length[c11]),seg(q1,contact(c11,'end',q1),av1)],True,120)],'Reverse at berth 2; cross onto track 1 before 6 Av.')
    path('canarsie_arrive_berth1',[phase([seg(q1,east1,c1)])],'Southbound arrival stays on track 1.')
    path('canarsie_arrive_berth2',[phase([seg(q1,east1,contact(c843,'start',q1)),seg(c843,0,length[c843]),seg(q2,contact(c843,'end',q2),c2)])],'Southbound arrival crosses into physical berth 2 before stopping.')
    can1north=[seg(q1,c1,contact(c841,'end',q1)),seg(c841,length[c841],0)]
    path('canarsie_depart_berth1',[phase(can1north+[seg(q2,contact(c841,'start',q2),e2)],True,120)],'Reverse at berth 1 and cross onto track 2 before East 105.')
    path('canarsie_depart_berth2',[phase([seg(q2,c2,e2)],True,120)],'Reverse at berth 2 and depart north on track 2.')
    myrtle_join=contact(cm,'end',store);relay_centre=myrtle_join+25+155/2
    out_relay=[seg(q1,m1,contact(cm,'start',q1)),seg(cm,0,length[cm]),seg(store,myrtle_join,relay_centre)]
    in_relay=[seg(store,relay_centre,0),seg(q2,contact(store,'start',q2),m2)]
    path('myrtle_reverse',[phase(out_relay),phase(in_relay,True,120)],'Clear Q317 with the whole train, stop on the middle track, reverse, then return to the northbound platform.')
    path('myrtle_continue_empty_to_canarsie',[phase([seg(q1,m1,c1)])],'Continue south without passengers rather than reverse at Myrtle.')
    path('east105_position_from_berth1',[phase(can1north+[seg(q2,contact(c841,'start',q2),e2)],True,120)],'Empty positioning trip from Canarsie berth 1 to the northbound East 105 starting platform.')
    path('east105_position_from_berth2',[phase([seg(q2,c2,e2)],True,120)],'Empty positioning trip from Canarsie berth 2 to East 105.')
    path('myrtle_to_east105',[phase([seg(q1,m1,c1)]),phase(can1north+[seg(q2,contact(c841,'start',q2),e2)],True,120)],'Continue empty to Canarsie, reverse, then position at East 105. No train appears at East 105.')

    # Derive the yard's branch tree from endpoints touching line interiors, never crossings.
    yard=[k for k in parts if re_numbered(k)]
    parent={};branch=defaultdict(list)
    for k in yard:
        p=point(k,0);choices=[]
        for target in yard+[y3]:
            if target==k or p.distance(geom[target])*FT>.25:continue
            at=offset(target,p)
            if target==y3 or .25<at<length[target]-.25:choices.append((target,at))
        assert len(choices)==1,(k,choices)
        parent[k]=choices[0];branch[choices[0][0]].append(choices[0][1])
    tail=contact(cyin,'end',y3)-155/2-10
    assert tail-155/2>=5
    slots=[]
    for k in sorted(yard):
        centre=length[k]-5-155/2
        if centre-155/2<max(branch[k],default=0)+10:continue
        slots.append(dict(slot_id=k,part_id=k,centre_m=centre,max_train_length_m=155,
            clearance_after_last_branch_m=centre-155/2-max(branch[k],default=0),capacity=1,
            status='research_berth_from_geometry_not_confirmed_operating_storage'))
    assert len(slots)==20,len(slots)
    def yard_route(k,end,root_start):
        trail=[];seen=set()
        while k!=y3:
            assert k not in seen;seen.add(k)
            trail.append(seg(k,0,end));k,end=parent[k]
        return [seg(y3,root_start,end)]+list(reversed(trail))
    def reverse(segments):return [seg(s['part_id'],s['to_m'],s['from_m']) for s in reversed(segments)]
    inbound1=can1north+[seg(q2,contact(c841,'start',q2),contact(cyin,'start',q2)),seg(cyin,0,length[cyin]),seg(y3,contact(cyin,'end',y3),tail)]
    inbound2=[seg(q2,c2,contact(cyin,'start',q2)),seg(cyin,0,length[cyin]),seg(y3,contact(cyin,'end',y3),tail)]
    for s in slots:
        k=s['part_id'];sid=k.split('::')[0].replace('BMT-AY-','')
        for berth,approach in [(1,inbound1),(2,inbound2)]:
            path(f'park_{sid}_from_berth{berth}',[phase(approach,True,120),phase(yard_route(k,s['centre_m'],tail),True,60)],'Reverse into yard access tail, clear its switch, reverse into assigned numbered storage track.')
        path(f'putin_{sid}_east105',[phase(reverse(yard_route(k,s['centre_m'],contact(cyout,'end',y3)))+[seg(cyout,length[cyout],0),seg(q2,contact(cyout,'start',q2),e2)],True,120)],'Leave storage through Q823 onto track 2 northbound; start passenger service at East 105.')
        path(f'putin_{sid}_canarsie',[phase(reverse(yard_route(k,s['centre_m'],tail)),True,120),phase([seg(y3,tail,contact(cyin,'end',y3)),seg(cyin,length[cyin],0),seg(q2,contact(cyin,'start',q2),c2)],True,60)],'Use the yard access tail to reverse, then approach Canarsie berth 2 southbound; reverse again for passenger departure.')
        s['entry_movement_ids']=[f'park_{sid}_from_berth1',f'park_{sid}_from_berth2']
        s['exit_to_east105']=f'putin_{sid}_east105';s['exit_to_canarsie']=f'putin_{sid}_canarsie'
    stub_centre=contact(c17,'end',stub)+25+155/2
    path('initial_8av_storage_to_canarsie',[phase([seg(stub,stub_centre,contact(c17,'end',stub)),seg(c17,length[c17],0),seg(q1,contact(c17,'start',q1),a1)],True,60),phase([seg(q1,a1,c1)],True,120)],'Initial empty transfer from the separate 8 Av storage piece via 8 Av berth 1 to Canarsie.')
    for number,centre in [(1,relay_centre),(2,350.0)]:
        assert centre+155/2<length[store]-25
        path(f'initial_myrtle_storage{number}_to_canarsie',[phase([seg(store,centre,length[store]),seg(q1,contact(store,'end',q1),c1)])],'Initial empty transfer south from the Myrtle middle track to Canarsie.')
    save(out,'l_research_movements',list(paths.values()))
    comparison_paths={k:set_crossover_speed(v,CROSSOVER_COMPARISON) for k,v in paths.items()}
    save(out,'l_research_movements_15mph',list(comparison_paths.values()))
    dump(out.parent/'configs/l_speed_profiles.json',{
        label:dict(crossover_speed_mph=mph,crossover_speed_m_s=speed,storage_speed_m_s=5.0,
                   terminal_preparation_s=120,movements=filename,verified_local_speed=False,
                   status=status,comparison_scope='Only crossover speed changes; geometry, train length, fleet, storage speed and preparation are held fixed.')
        for label,mph,speed,filename,status in [
            ('base_10mph',10,CROSSOVER_BASE,'l_research_movements.parquet','User-approved provisional assumption informed by the 2016 general switch rule; current local exceptions unverified.'),
            ('comparison_15mph',15,CROSSOVER_COMPARISON,'l_research_movements_15mph.parquet','User-approved hypothetical comparison; not a verified permitted speed.')]})
    save(out,'l_research_yard_berths',slots)
    dump(out/'l_movement_rules.json',dict(
        evidence_status='explicit_research_rules_not_verified_NYCT_permissions',train_length_m=150,
        permitted_train_length_range_m=[145,155],mainline_speed_m_s=20,crossover_speed_m_s=CROSSOVER_BASE,storage_speed_m_s=5,
        yard_clearance_m=10,buffer_clearance_m=5,mainline_clearance_m=25,
        terminal_preparation_s=120,additional_yard_reversal_s=60,
        assumption_ranges={'crossover_speed_m_s':[CROSSOVER_BASE,CROSSOVER_COMPARISON],'yard_clearance_m':[5,10,15],
            'buffer_clearance_m':[5,5,10],'additional_yard_reversal_s':[30,60,120]},
        sensitivity_rule='Regenerate movements, clearances and fleet feasibility for changed parameters. Base-profile checks do not certify all combinations of sensitivity values.',
        terminal_berths={'L01':2,'L29':2},myrtle_initial_storage_positions=2,myrtle_service_relay_positions=1,numbered_yard_berths=len(slots),
        yard_tail_parking_allowed=False,
        speed_rule='Provisional 10 mph (4.4704 m/s) on crossover connectors; hypothetical comparison 15 mph (6.7056 m/s). Storage pieces retain the separate 5 m/s assumption; straight mainline 20 m/s. The lower limit applies where restrictions overlap. Slow regions extend 77.5 m on each side for whole-train clearance. Current local permissions, terminal approach profile and brake-test timing remain unverified. See l_speed_profiles.json.',
        terminal_policy='Reserve a free arrival berth before entering. Arrive and reverse in that same berth; use its matching departure path. Passenger direction N/S is not a physical terminal track assignment.',
        storage_policy='Prefer a numbered yard berth for Canarsie waits above 1000 seconds; otherwise use a terminal berth. If full, wait on the approach under train protection. Never create a slot or vehicle. Request put-in early enough for its complete movement and terminal preparation.',
        resource_rule='For each local shunt, reserve its switch zones together with an exit space that fits the whole train before entering; wait at the current protected position if unavailable. Release each zone after the rear clears plus margin. Long empty mainline runs use rolling protection and request the next terminal berth only on its approach; never lock both distant terminals for the whole journey. A waiting train retains its occupied track footprint. Empty trains obey the same mainline protection as passenger trains.',
        switch_conflict_groups={
            '8av_throat':{'parts':[c11,c13,c17],'mainline_intervals_m':{q1:[170,340],q2:[170,340]},'capacity':1},
            'myrtle_throat':{'parts':[cm],'mainline_intervals_m':{q1:[9830,9950],q2:[9830,9950],store:[0,myrtle_join+25]},'capacity':1},
            'canarsie_throat':{'parts':[c841,c843,cyin,cyout],'mainline_intervals_m':{q1:[15980,16300],q2:[15980,16300]},'capacity':1},
            'yard_access':{'parts':[y3],'mainline_intervals_m':{},'capacity':1}},
        same_track_and_ladder_conflicts='Track portions occupied by train bodies are exclusive. Passing a branch requires its conflicting straight and diverging routes to be free, including branches on numbered yard tracks. Parked trains must fit beyond the last branch.',
        dispatch_rule='No RL route choice. Follow the assigned trip and the selected physical berth path. If a train is late, its next assigned trip waits; never borrow an extra train automatically.',
        preparation_accounting='Count each preparation pause once. The same-terminal fleet allowance and the departure-path pause describe the same 120 seconds before published departure; do not add them together. Yard arrival followed by a passenger departure needs its final terminal preparation as recorded in the departure path.',
        initialization_rule='Fixed fleet exists before warm-up. Remote storage trains transfer to Canarsie during the Sunday warm-up, before Monday Myrtle short turns begin. Reserve the same resources as other trains. Do not reset vehicles or queues at the November 16 scoring boundary.'))

    # Build November duties from the actual saved calendar, including a preceding Sunday.
    patterns={r['pattern_id']:r for r in read('service_patterns')}
    research_service_paths=[]
    for p in read('l_review_paths'):
        pat=patterns[p['pattern_id']];origin=pat['station_ids'][0];dest=pat['station_ids'][-1]
        research_service_paths.append(dict(pattern_id=p['pattern_id'],normal_platform_ids=p['platform_ids'],normal_section_ids=p['section_ids'],
            origin_station=origin,destination_station=dest,
            departure_movement_choices=['8av_depart_berth1','8av_depart_berth2'] if origin=='L01' else ['canarsie_depart_berth1','canarsie_depart_berth2'] if origin=='L29' else [],
            departure_replaces_first_mainline_section=origin in ['L01','L29'],
            arrival_movement_choices=['8av_arrive_berth1','8av_arrive_berth2'] if dest=='L01' else ['canarsie_arrive_berth1','canarsie_arrive_berth2'] if dest=='L29' else [],
            arrival_replaces_last_mainline_section=dest in ['L01','L29'],
            East105_requires_completed_empty_positioning=origin=='L28',
            Myrtle_north_start_requires_completed_reversal=origin=='L17',
            terminal_binding_rule='Direction-coded passenger stop selects service, not track. Bind to the actually reserved physical berth. Replace the adjacent mainline section with the berth-specific path; do not append it and traverse the section twice.',
            route_selection='fixed service and finite-fleet plan; dispatcher selects an available berth, not RL rerouting',
            complete_research_movement_definition=True,verified_NYCT_permission=False))
    save(out,'l_research_service_paths',research_service_paths)
    templates=[r for r in read('trip_templates') if r['service']=='L']
    selected={r['trip_id'] for r in templates};times=defaultdict(list)
    for r in read('stop_times'):
        if r['trip_id'] in selected:times[r['trip_id']].append(r)
    service_paths={r['pattern_id']:r for r in research_service_paths};terminal_checks=[]
    for t in templates:
        rows=sorted(times[t['trip_id']],key=lambda r:r['stop_sequence']);binding=service_paths[t['pattern_id']]
        for end,key in [('departure','departure_movement_choices'),('arrival','arrival_movement_choices')]:
            for movement in binding[key]:
                available=rows[1]['departure_s']-rows[0]['departure_s'] if end=='departure' else rows[-1]['arrival_s']-rows[-2]['departure_s']
                # Preparation at the origin occurs before published departure, not inside the first travel interval.
                minimum=sum(phase_motion_seconds(p['segments']) for p in paths[movement]['phases'])+(10 if end=='departure' else 0)
                terminal_checks.append(dict(trip_id=t['trip_id'],end=end,movement_id=movement,available_s=available,
                    minimum_motion_and_stop_s=minimum,passes_clear_track_bound=minimum<=available+1e-9,
                    delay_if_used_at_least_s=max(0,minimum-available)))
    save(out,'l_terminal_interval_audit',terminal_checks,True)
    comparison_checks=[]
    for r in terminal_checks:
        minimum=sum(phase_motion_seconds(p['segments']) for p in comparison_paths[r['movement_id']]['phases'])+(10 if r['end']=='departure' else 0)
        comparison_checks.append(dict(r,minimum_motion_and_stop_s=minimum,passes_clear_track_bound=minimum<=r['available_s']+1e-9,delay_if_used_at_least_s=max(0,minimum-r['available_s'])))
    save(out,'l_terminal_interval_audit_15mph',comparison_checks,True)
    calendar=read('calendar');exceptions=read('calendar_dates')
    instances=[dict(r,phase='evaluation') for r in read('trip_instances_28day') if r['service']=='L']
    warm=date(2026,11,15);epoch=service_epoch(warm);active=active_services(warm,calendar,exceptions)
    for t in templates:
        if t['service_id'] not in active:continue
        instances.append(dict(instance_id=trip_key(warm,t['trip_id']),service_date=warm.isoformat(),source_trip_id=t['trip_id'],
            source_route_id='L',service='L',service_id=t['service_id'],pattern_id=t['pattern_id'],service_epoch_utc_s=epoch,
            departure_utc_s=epoch+t['first_departure_s'],arrival_utc_s=epoch+t['last_arrival_s'],phase='warmup'))
    instances.sort(key=lambda r:(r['departure_utc_s'],r['instance_id']))
    fleet=[];duties=[];links=[]
    def transition(end,origin):
        if end==origin:return (300,'myrtle_reverse') if end=='L17' else (120,'same_terminal_berth_reverse')
        if (end,origin)==('L29','L28'):return 240,'east105_position_from_assigned_berth'
        if end=='L17' and origin in ['L29','L28']:return 900,'myrtle_to_east105' if origin=='L28' else 'myrtle_continue_empty_to_canarsie'
        return None
    for r in instances:
        p=patterns[r['pattern_id']];origin=p['station_ids'][0];dest=p['station_ids'][-1]
        options=[]
        for v in fleet:
            change=transition(v['end'],origin)
            if change and v['time']+change[0]<=r['departure_utc_s']:
                options.append((*fleet_preference(v,origin),change))
        if options:
            _,_,idx,(seconds,movement)=min(options);v=fleet[idx]
            links.append(dict(vehicle_id=v['vehicle_id'],previous_instance=v['last_instance'],next_instance=r['instance_id'],
                from_station=v['end'],to_station=origin,previous_arrival_utc_s=v['time'],next_departure_utc_s=r['departure_utc_s'],
                available_s=r['departure_utc_s']-v['time'],minimum_transition_s=seconds,movement_rule=movement,
                actual_departure_rule='max(requested departure, actual completion of previous trip and all required movement/preparation)',
                includes_traffic_delay=False))
        else:
            idx=len(fleet);v=dict(vehicle_index=idx,vehicle_id=f'L{idx+1:03d}',first_instance=r['instance_id'],
                first_departure_utc_s=r['departure_utc_s'],first_origin=origin);fleet.append(v)
        duty=dict(r,vehicle_id=v['vehicle_id'],origin=origin,destination=dest,direction=p['direction_id'],
            arrival_berth_rule='first reservable physical berth; retain it through reversal' if dest in ['L01','L29'] else 'scheduled station platform',
            fixed_assignment=True,actual_trip_times_verified=False)
        duties.append(duty);v.update(end=dest,time=r['arrival_utc_s'],last_instance=r['instance_id'])
    assert len(fleet)==25, 'Changed timetable requires review of initial storage capacity and fleet plan'
    for r in links:
        movement=r['movement_rule']
        required=max(paths[k]['planning_seconds'] for k in ['east105_position_from_berth1','east105_position_from_berth2']) if movement=='east105_position_from_assigned_berth' else paths[movement]['planning_seconds'] if movement in paths else 120
        assert required<=r['minimum_transition_s']<=r['available_s'],(movement,required,r)
    assert len([r for r in duties if r['phase']=='evaluation'])==14748
    # All 25 vehicles are present initially: 20 yard tracks, 2 Canarsie berths,
    # the separate 8 Av storage piece, and two non-overlapping Myrtle storage positions.
    initial=[];ordered=sorted(fleet,key=lambda v:(v['first_departure_utc_s'],v['vehicle_id']))
    for v,part,centre,location in [(ordered[0],q1,c1,'canarsie_berth1'),(ordered[1],q2,c2,'canarsie_berth2')]:
        initial.append(dict(vehicle_id=v['vehicle_id'],part_id=part,centre_m=centre,location=location,
            orientation='S',release_rule='Reverse using the same-berth departure path; retain this vehicle identity.'))
    for v,s in zip(ordered[2:22],slots):
        initial.append(dict(vehicle_id=v['vehicle_id'],part_id=s['part_id'],centre_m=s['centre_m'],location=s['slot_id'],
            orientation='toward_buffer',release_rule=s['exit_to_east105'] if v['first_origin']=='L28' else s['exit_to_canarsie']))
    remote=[(ordered[22],stub,stub_centre,'initial_8av_storage_to_canarsie'),
            (ordered[23],store,350.0,'initial_myrtle_storage2_to_canarsie'),
            (ordered[24],store,relay_centre,'initial_myrtle_storage1_to_canarsie')]
    for v,part,centre,movement in remote:
        initial.append(dict(vehicle_id=v['vehicle_id'],part_id=part,centre_m=centre,location=movement,
            orientation='S',release_rule=movement))
    initial_routes=[]
    for r in initial:
        v=next(x for x in fleet if x['vehicle_id']==r['vehicle_id'])
        rule=r['release_rule'];moves=[rule] if rule in paths else []
        if r['location'].startswith('initial_') and v['first_origin']=='L28':moves.append('east105_position_from_berth1')
        initial_routes.append(dict(vehicle_id=v['vehicle_id'],first_instance=v['first_instance'],
            first_origin=v['first_origin'],first_departure_utc_s=v['first_departure_utc_s'],
            prescribed_movement_ids=moves,initial_location=r['location'],
            terminal_preparation_required_s=120 if v['first_origin']=='L29' else 0,
            waiting_rule='If waiting between these movements, retain the same vehicle in an explicitly reserved berth or numbered yard slot. Use the published yard entry/exit paths; no relocation by assignment.'))
    for r in initial:assert 0<=r['centre_m']-77.5<r['centre_m']+77.5<=length[r['part_id']]
    for i,a in enumerate(initial):
        for b in initial[i+1:]:
            if a['part_id']==b['part_id']:assert abs(a['centre_m']-b['centre_m'])>=180
    save(out,'l_november_fleet',fleet,True);save(out,'l_november_duties',duties)
    save(out,'l_november_vehicle_links',links)
    save(out,'l_initial_vehicle_positions',initial,True)
    save(out,'l_initial_positioning',initial_routes)
    # Exact aggregate berth-pressure audit: no claim that nominal requests never queue.
    occupancy=[]
    for station,capacity in [('L01',2),('L29',22),('L17',2)]:
        events=[]
        for r in links:
            if r['from_station']==station and r['to_station']==station:
                events.extend([(r['previous_arrival_utc_s'],1),(r['next_departure_utc_s'],-1)])
        count=peak=0
        for _,delta in sorted(events):count+=delta;peak=max(peak,count)
        occupancy.append(dict(location=station,peak_same_station_layovers=peak,declared_platform_plus_storage_capacity=capacity,
            peak_within_aggregate_capacity=peak<=capacity,individual_movement_schedule_verified=False,
            coverage='Same-station paired layovers only; excludes initial/final parking, positioning and shunt timing. Not a complete storage feasibility test.'))
    save(out,'l_layover_capacity_audit',occupancy,True)
    config=dict(fleet_size=len(fleet),physical_vehicle_ids=[v['vehicle_id'] for v in fleet],
        requested_service_dates=['2026-11-16','2026-12-13'],warmup_service_date='2026-11-15',
        initial_setup_utc_s=min(r['departure_utc_s'] for r in instances)-7200,
        scoring_start_utc_s=service_epoch(date(2026,11,16)),scoring_end_utc_s=service_epoch(date(2026,12,14)),
        initial_positions='data/l_initial_vehicle_positions.parquet',duties='data/l_november_duties.parquet',
        initialization='Use two hours of setup before Sunday requests; all vehicles already exist in listed storage/platform positions. Remote Monday-duty vehicles transfer during Sunday warm-up after storage capacity is available. Release the farther Myrtle storage train before the nearer one for southbound transfers. Retain every state across midnight. Score by timestamps, not only service-date labels.',
        terminal_and_yard_admission='Capacity constrained and queued; a requested movement does not reserve a second train. Yard access tail is a maneuvering space, never a parking slot.',
        source='Offline synthetic assignment to November GTFS; not the August source vehicle chains or actual NYCT car assignments',
        assignment_preference='Same origin first. At 8 Av, oldest eligible arrival first to prevent repeated bypass and long platform waits; at Canarsie and Myrtle retain recent-arrival preference with the existing storage/turnback movements. All minimum transitions retained. Fixed offline research assignment, not verified NYCT vehicle workings.',
        trip_release='Fixed trip-to-vehicle links. Actual previous arrival, shunt completion and preparation control release. Delay propagates to later duties. No spawning, teleportation, reassignment or resets.',
        after_last_duty='Retain the physical train at a protected berth or route it to an available storage slot; do not delete it. Drain and end-of-run storage are simulator checks.',
        timing_limit='Minimum transition allowances and aggregate storage checks are static checks only. No proof of full-timetable punctuality, joint switch scheduling or queue-free initialization.')
    dump(out.parent/'configs/l_fleet_plan.json',config)
    summary=dict(L_operating_input_definition_complete=True,L_simulator_verified=False,
        research_movement_paths=len(paths),numbered_yard_berths=len(slots),fixed_fleet_size=len(fleet),
        evaluation_duties=sum(r['phase']=='evaluation' for r in duties),warmup_duties=sum(r['phase']=='warmup' for r in duties),
        vehicle_links=len(links),positioning_links=dict(Counter(r['movement_rule'] for r in links)),
        terminal_variant_checks=len(terminal_checks),terminal_variant_interval_failures=sum(not r['passes_clear_track_bound'] for r in terminal_checks),
        maximum_terminal_variant_shortfall_s=max(r['delay_if_used_at_least_s'] for r in terminal_checks),
        completion_checks=dict(all_five_patterns_have_prescribed_movement_rules=True,
            terminal_berth_arrival_departure_paths_connected=True,myrtle_reversal_has_full_train_clearance=True,
            east105_starts_require_empty_positioning=True,finite_fleet_assigned_to_every_requested_trip=True,
            nominal_vehicle_duties_do_not_overlap=True,initial_25_vehicles_have_distinct_fitting_positions=True,
            movement_endpoint_continuity_and_junction_angles_checked=True,
            assumptions_distinguished_from_NYCT_permissions=True,
            all_terminal_variants_fit_published_intervals=all(r['passes_clear_track_bound'] for r in terminal_checks),
            joint_terminal_yard_and_mainline_timing_simulated=False,nominal_timetable_performance_verified=False),
        remaining_stage2_checks=['Execute setup and warm-up without overlap or inaccessible storage; verify readiness at scoring start.',
            'Check the full train footprint, terminal berth selection, switch conflicts, yard ladder access and rear clearance.',
            'Run all duties with the fixed 25 trains; measure lateness and queues. Revise the development fleet if evidence requires, not during final policy comparisons.',
            'Verify long storage gaps, final storage, delayed reuse and no vehicles appearing/disappearing.'],
        full_Stage1_complete=False,simulation_ready=False)
    dump(out/'l_completion.json',summary)
    review=json.loads((out/'l_operating_review.json').read_text())
    review['movement_and_fleet_followup']='l_completion.json'
    review['complete_operating_paths']=5
    review['complete_operating_paths_basis']='Research definitions in l_research_service_paths; these replace terminal sections of the preliminary mainline-only l_review_paths.'
    review['mainline_time_check_scope']='The earlier optimistic bound excludes berth-specific terminal movements. Their additional failures are retained in l_terminal_interval_audit.'
    review['completion_checks'].update(terminal_and_short_trip_paths_complete=True,November_finite_fleet_complete=True)
    review['remaining']=summary['remaining_stage2_checks'];review['L_stage1_complete']=True
    review['L_stage1_complete_definition']='L operating input definitions under declared research assumptions; not full project Stage 1 or demonstrated operational feasibility.'
    dump(out/'l_operating_review.json',review)
    profile_path=out.parent/'configs/l_operating_assumptions.json'
    profile=json.loads(profile_path.read_text())
    profile['movement_rules']='../data/l_movement_rules.json';profile['fleet_plan']='l_fleet_plan.json'
    profile['speed_profiles']='l_speed_profiles.json'
    profile['active_speed_profile']='base_10mph'
    profile['protection_rule']='Use prescribed research paths in l_movement_rules.json. Reserve each local switch movement with room for the whole train to leave it; keep braking clearance on mainline runs and release occupied track only after the rear clears. These rules still require simulator checks.'
    profile['readiness']='L movement and finite-fleet definitions are supplied under research assumptions. Execute Stage 2 setup, protection and timetable checks before experiments; terminal-variant timing shortfalls are explicitly retained.'
    dump(profile_path,profile)
    assumptions=json.loads((out.parent/'configs/assumptions.json').read_text())
    assumptions['L_movement_rules']='../data/l_movement_rules.json'
    assumptions['L_fleet_plan']='l_fleet_plan.json'
    assumptions['fleet']='L has a synthetic fixed 25-vehicle assignment to all requested November-feed duties, plus Sunday warm-up and initial positions. Expanded fleet is unresolved. Actual late reuse, storage and conflicts require Stage 2 execution checks.'
    assumptions['track_rule']='Raw geometry candidates remain unapproved. L research movements are explicitly enumerated in l_research_movements and labeled as assumed operating permissions; only those paths and their protection rules may be used. No passenger transfer creates a train connection.'
    dump(out.parent/'configs/assumptions.json',assumptions)
    validation=json.loads((out/'validation.json').read_text());validation['L_completion']='l_completion.json'
    for b in validation['blocking_items']:
        if b['id'] in ['TRACK_MOVEMENTS','FLEET']:
            b['scope']='expanded; L execution checks belong to Stage 2'
            b['issue']='L movement and finite-fleet definitions are complete under labeled research assumptions. Expanded inputs remain unresolved; L joint timing and behavior still need simulator tests.'
            b['next_action']='Execute the defined L movements and fixed fleet in Stage 2; complete equivalent inputs for expanded services.'
        if b['id']=='TRAIN_OPERATING_VALUES':
            b['issue']=f"L development values are defined. The 10 mph base terminal checks retain shortfalls up to {summary['maximum_terminal_variant_shortfall_s']:.2f} seconds. The 15 mph comparison is hypothetical. Full timetable performance, calibration and expanded settings remain unverified."
    dump(out/'validation.json',validation)
    return summary

def re_numbered(part):
    return part.startswith('BMT-AY-') and part.split('::')[0].removeprefix('BMT-AY-').isdigit()

if __name__=='__main__':print(json.dumps(build(),indent=2))
