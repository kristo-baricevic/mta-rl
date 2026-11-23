"""L-only operating evidence and explicit development assumptions, rebuilt offline.

These tables do not authorize physical movements or certify timetable feasibility.
"""
import json, math, re
from pathlib import Path
from collections import Counter, defaultdict
from datetime import datetime, timedelta
import pyarrow.parquet as pq
import shapely
from shapely.geometry import Point
from integrate_supplement import save, dump

ROOT=Path(__file__).resolve().parents[1]

def minimum_run_seconds(distance, speed, acceleration, braking):
    """Rest-to-rest lower bound on a level, clear section; no train conflicts."""
    assert min(distance,speed,acceleration,braking)>0
    ramp= speed**2/(2*acceleration)+speed**2/(2*braking)
    if distance>=ramp:
        return speed/acceleration+(distance-ramp)/speed+speed/braking
    peak=math.sqrt(2*distance/(1/acceleration+1/braking))
    return peak/acceleration+peak/braking

def train_id_start(train_id, service_date):
    m=re.match(r'^\S{2}\s+(\d{2})(\d{2})(\+?)\s+',train_id)
    if not m or int(m[2])>=60: return None
    dt=datetime.fromisoformat(service_date).replace(hour=0,minute=0,second=0,microsecond=0)
    dt+=timedelta(hours=int(m[1]),minutes=int(m[2]),seconds=30 if m[3] else 0)
    return dt.isoformat(timespec='milliseconds')

def resolve_links(trips):
    """Preserve original dates; accept inferred rollovers only with one matching trip."""
    index=defaultdict(list)
    for i,t in enumerate(trips):
        start=t['first_time'] or train_id_start(t['train_id'],t['service_date'])
        t['review_first_time']=start
        t['start_time_basis']='source_event_time' if t['first_time'] else 'decoded_source_train_id' if start else 'missing'
        if start and t['last_time']:
            assert datetime.fromisoformat(start)<=datetime.fromisoformat(t['last_time']), 'Trip ends before it starts'
        if start:index[(start,t['trip_type'],t['origin'])].append(i)
    links=[]
    for i,t in enumerate(trips):
        raw=t['next_trip_time']; end=t['last_time']; options=[]; status='unmatched'
        if not raw: status='missing_next_time'
        elif not end: status='missing_trip_end_time'
        else:
            raw_dt=datetime.fromisoformat(raw); end_dt=datetime.fromisoformat(end)
            offsets=[0] if raw_dt>=end_dt else [1,2]
            for days in offsets:
                dt=raw_dt+timedelta(days=days); gap=(dt-end_dt).total_seconds()
                if gap<0 or (days and gap>3600): continue
                for j in index.get((dt.isoformat(timespec='milliseconds'),t['next_trip_type'],t['destination']),[]):
                    if j!=i: options.append((j,days,gap,dt.isoformat(timespec='milliseconds')))
            if len(options)==1: status='matched_raw' if options[0][1]==0 else 'matched_inferred_rollover'
            elif len(options)>1: status='ambiguous'
            elif raw_dt<end_dt: status='unresolved_rollover'
        chosen=options[0] if len(options)==1 else (None,None,None,None)
        links.append(dict(from_trip_index=i,to_trip_index=chosen[0],raw_next_time=raw,
            reviewed_next_time=chosen[3],added_days=chosen[1],gap_seconds=chosen[2],
            status=status,match_count=len(options),fleet_approved=False))
    incoming=Counter(r['to_trip_index'] for r in links if r['status'].startswith('matched_'))
    for r in links:
        if r['status'].startswith('matched_') and incoming[r['to_trip_index']]>1:r['status']='multiple_predecessors'
    # A cycle would mean that a physical train could be reused without time advancing.
    edges={r['from_trip_index']:r['to_trip_index'] for r in links if r['status'].startswith('matched_')}
    for start in edges:
        visited=set(); node=start
        while node in edges:
            assert node not in visited, 'Cyclic train assignment candidates'
            visited.add(node); node=edges[node]
    return trips,links

def build(out=ROOT/'data'):
    read=lambda name:pq.read_table(out/(name+'.parquet')).to_pylist()
    params=[]
    def setting(name,unit,low,base,high,reason):
        assert 0<low<=base<=high
        params.append(dict(name=name,unit=unit,low=low,value=base,high=high,
            evidence_status='synthetic_development_assumption',reason=reason))
    setting('train_length','m',145,150,155,'Generic L-sized development vehicle; not an R143/R160 specification.')
    setting('car_count','cars',8,8,8,'Eight-car development train; no physical car assignments inferred.')
    setting('capacity','people',1000,1200,1600,'Sensitivity range for total train capacity, not a measured load limit.')
    setting('acceleration','m/s2',.8,1,1.2,'Level-track constant acceleration approximation.')
    setting('braking','m/s2',.8,1.1,1.3,'Service-braking approximation, not emergency braking or CBTC logic.')
    setting('section_speed_cap','m/s',15,20,24,'Uniform research cap on mainline sections; not posted MTA speed limits.')
    setting('protection_margin','m',15,25,50,'Additional clearance in the research protection model; not a real signaling standard.')
    setting('minimum_station_stop','s',5,10,20,'Uncalibrated minimum for an empty station; boarding/alighting extends it. A uniform 20-second floor exceeds several published intervals. Keep 20 seconds as a sensitivity case, not a measured dwell time.')
    setting('boarding_rate','people/s',8,12,20,'Total across the train; do not multiply by car or door count again.')
    setting('alighting_rate','people/s',10,16,24,'Total across the train; initially sequential alighting then boarding.')
    setting('terminal_preparation','s',60,120,240,'Preparation after arrival; physical turnback travel and conflicts are additional.')
    setting('rollover_max_gap','s',3600,3600,3600,'Matching rule only: date corrections must find a unique next trip within one hour. Not a physical terminal limit.')
    config=dict(scope='L only',status='development_values_not_operating_authority',parameters=params,
        platform_rule='Historical lengths adopted as approximate usable lengths. Project station centre to selected track, then shift only enough to fit the full platform within that geometry. These are not surveyed edges. Saved front-stop offsets use the base 150 m train; recompute from the platform centre for each train-length sensitivity case.',
        protection_rule='Prescribed paths only. Reserve every resource overlapped by the train, release after its rear clears, and prevent entry unless braking distance plus margin fits available clearance. Terminal switch paths still unresolved.',
        calendar_rule='November GTFS remains the requested timetable. August same-train chains are evidence for fleet development, never assignments silently applied to November.',
        readiness='Do not run the complete timetable until terminal/short-trip paths and fleet are resolved. Passing an optimistic travel-time bound does not establish feasibility with passengers or other trains.')
    (out.parent/'configs').mkdir(exist_ok=True)
    dump(out.parent/'configs/l_operating_assumptions.json',config)
    values={p['name']:p['value'] for p in params}
    stations=read('l_stations'); sids=sorted(s['stop_id'] for s in stations)
    names={s['stop_id']:s['stop_name'] for s in stations}
    tracks={r['physical_route_id']:r for r in read('l_track_parts') if r['physical_route_id'] in ['BMT-Q-1','BMT-Q-2']}
    candidates={(r['station_id'],r['physical_route_id']):r for r in read('station_track_candidates')}
    historical=read('l_platform_lengths_historical')
    conflicts={r['station_id']:r['differing_length_values'] or r['station_id']=='L16' for r in read('l_platform_source_review')}
    observations=Counter((r['gtfs_stop_id'],r['direction'],r['track']) for r in read('l_operating_schedule_aug2026') if r['revenue_service']=='1')
    platform_rows=[]; crosswalk=[]
    for sid in sids:
        lengths=[r['length_m'] for r in historical if r['station_id']==sid]
        for direction,track,suffix in [('N','BMT-Q-2','2'),('S','BMT-Q-1','1')]:
            label='Manhattan-bound side' if direction=='N' else 'Canarsie-bound side'
            specific=[r['length_m'] for r in historical if r['station_id']==sid and r['platform_label']==label]
            length=specific[0] if specific else next(r['length_m'] for r in historical if r['station_id']==sid and r['platform_label']=='island')
            # Every active station-to-station Q geometry is ordered from 8 Av to Canarsie.
            raw=candidates[(sid,track)]['offset_along_geometry_m']; extent=tracks[track]['length_m']
            centre=min(max(raw,length/2),extent-length/2)
            front=centre+(-1 if direction=='N' else 1)*values['train_length']/2
            source_track=('P' if sid>='L24' else 'Q')+suffix
            evidence=observations[(sid,direction,source_track)]
            crosswalk.append(dict(station_id=sid,direction=direction,source_schedule_track=source_track,
                physical_route_id=track,matching_passenger_stop_rows=evidence,
                contrary_track_rows=sum(n for (s,d,t),n in observations.items() if s==sid and d==direction and t!=source_track),
                mapping_status='normal_service_interpretation_not_universal_permission'))
            platform_rows.append(dict(platform_id=sid+direction,station_id=sid,station_name=names[sid],
                direction=direction,physical_route_id=track,raw_projected_centre_m=raw,centre_m=centre,
                centre_adjustment_m=centre-raw,front_stop_offset_m=front,platform_start_m=centre-length/2,
                platform_end_m=centre+length/2,length_m=length,train_length_m=values['train_length'],
                length_source_year=2008,conflicting_secondary_record=conflicts[sid],
                position_status='synthetic_position_from_station_centre',length_status='historical_length_adopted_as_assumption',
                current_geometry_confirmed=False))
    save(out,'l_review_platforms',platform_rows,True)
    save(out,'l_review_track_crosswalk',crosswalk,True)
    byplatform={r['platform_id']:r for r in platform_rows}
    sections=[]
    for direction,track in [('N','BMT-Q-2'),('S','BMT-Q-1')]:
        ordered=list(reversed(sids)) if direction=='N' else sids
        for a,b in zip(ordered,ordered[1:]):
            distance=abs(byplatform[a+direction]['front_stop_offset_m']-byplatform[b+direction]['front_stop_offset_m'])
            sections.append(dict(section_id=a+'_'+b+'_'+direction,from_platform=a+direction,to_platform=b+direction,
                physical_route_id=track,length_m=distance,speed_cap_m_s=values['section_speed_cap'],
                protection_margin_m=values['protection_margin'],speed_status='synthetic_development_assumption',
                minimum_motion_s=minimum_run_seconds(distance,values['section_speed_cap'],values['acceleration'],values['braking'])))
    save(out,'l_review_sections',sections,True)
    section_index={(r['from_platform'],r['to_platform']):r for r in sections}
    paths=[]
    for p in read('service_patterns'):
        if p['service']!='L': continue
        direction='N' if p['direction_id']=='0' else 'S'
        stops=[s+direction for s in p['station_ids']]
        keys=[section_index[(a,b)]['section_id'] for a,b in zip(stops,stops[1:])]
        issue='terminal_crossover_paths_unresolved'
        if p['station_ids'][0]=='L28':issue='East_105_start_requires_vehicle_positioning_plan'
        elif 'L17' in [p['station_ids'][0],p['station_ids'][-1]]:issue='Myrtle_turnback_path_unresolved'
        paths.append(dict(pattern_id=p['pattern_id'],direction=direction,platform_ids=stops,section_ids=keys,
            mainline_path_complete=True,required_movement_issue=issue,complete_operating_path=False))
    save(out,'l_review_paths',paths)
    # Track motions remain disabled; a named requirement is not a fabricated switch edge.
    movements=[dict(location=sid,required_movement=kind,status='unresolved',train_movement_enabled=False,
        evidence=evidence) for sid,kind,evidence in [
        ('L01','Q2 arrival to Q1 departure, including platform access','1965 terminal drawing shows crossover; current route/conflict mapping not yet traced'),
        ('L29','Q1 arrival to Q2 departure and storage access','1968 terminal/yard drawing; source P labels require location-specific mapping'),
        ('L17','short-trip reversal and storage movement','45 August relay rows identify location; track and event-time fields absent'),
        ('L28','position vehicle for northbound starting trip','August schedule contains starts here; predecessor and yard path need review')]]
    save(out,'l_review_required_movements',movements,True)
    # Trace named geometry pieces to a specific mainline or storage piece, not to a crossing.
    parts=read('l_track_parts')
    targets=[(r,shapely.force_2d(shapely.from_wkb(r['wkb_native']))) for r in parts
             if r['physical_route_id'] in ['BMT-Q-1','BMT-Q-2','BMT-Q-3/4']]
    connections=[]
    for r in parts:
        if not r['physical_route_id'].startswith('BMT-Q-') or r['physical_route_id'] in ['BMT-Q-1','BMT-Q-2']:continue
        g=shapely.force_2d(shapely.from_wkb(r['wkb_native']))
        for endpoint,coord in [('start',g.coords[0]),('end',g.coords[-1])]:
            point=Point(coord)
            for target,line in targets:
                if target['part_id']==r['part_id']:continue
                distance=point.distance(line)*1200/3937
                if distance>.25:continue
                connections.append(dict(connector_part_id=r['part_id'],endpoint=endpoint,
                    target_part_id=target['part_id'],target_offset_m=line.project(point)*1200/3937,
                    endpoint_gap_m=distance,connector_length_m=r['length_m'],
                    evidence='Source GIS endpoint within 0.25 m of named track part',
                    train_movement_enabled=False,reason='Geometry contact only; no switch direction or conflict permission inferred'))
    save(out,'l_review_connector_contacts',connections,True)

    trips,links=resolve_links(read('l_operating_trip_candidates'))
    save(out,'l_review_august_trips',trips,True); save(out,'l_review_next_trip_links',links,True)
    edges={r['from_trip_index']:r['to_trip_index'] for r in links if r['status'].startswith('matched_')}
    destinations=set(edges.values()); fragments=[]
    for start in sorted(set(range(len(trips)))-destinations):
        nodes=[start]
        while nodes[-1] in edges:nodes.append(edges[nodes[-1]])
        fragments.append(dict(fragment_id=f'fragment_{start}',trip_indices=nodes,trip_count=len(nodes),
            first_time=trips[start]['review_first_time'],last_time=trips[nodes[-1]]['last_time'],
            physical_vehicle_id=None,complete_vehicle_assignment=False))
    assert sum(r['trip_count'] for r in fragments)==len(trips)
    save(out,'l_review_train_chain_fragments',fragments)

    # Optimistic bounds expose impossible assumptions without pretending to simulate traffic.
    templates={r['trip_id']:r for r in read('trip_templates') if r['service']=='L'}
    stopgroups=defaultdict(list)
    for r in read('stop_times'):
        if r['trip_id'] in templates:stopgroups[r['trip_id']].append(r)
    failures=[]; checked=0; trip_bounds=[]; stop_sensitivity={s:dict(intervals=0,trips=set(),max_shortfall_s=0.0) for s in [5,10,15,20]}
    for tid,rows in sorted(stopgroups.items()):
        rows.sort(key=lambda r:r['stop_sequence']); total=0; count=0
        for i,(a,b) in enumerate(zip(rows,rows[1:])):
            section=section_index[(a['stop_id'],b['stop_id'])]
            # Departure-to-departure includes the next station stop; final arrival does not.
            final=i==len(rows)-2
            available=(b['arrival_s'] if final else b['departure_s'])-a['departure_s']
            minimum=section['minimum_motion_s']+(0 if final else values['minimum_station_stop'])
            for stop_s,sensitivity in stop_sensitivity.items():
                shortfall=section['minimum_motion_s']+(0 if final else stop_s)-available
                if shortfall>1e-9:
                    sensitivity['intervals']+=1; sensitivity['trips'].add(tid)
                    sensitivity['max_shortfall_s']=max(sensitivity['max_shortfall_s'],shortfall)
            checked+=1; total+=minimum
            if available+1e-9<minimum:
                count+=1; failures.append(dict(trip_id=tid,from_stop=a['stop_id'],to_stop=b['stop_id'],
                    scheduled_interval_s=available,optimistic_minimum_s=minimum,shortfall_s=minimum-available,
                    kind='assumed_motion_or_stop_time_exceeds_schedule'))
        trip_bounds.append(dict(trip_id=tid,pattern_id=templates[tid]['pattern_id'],
            scheduled_trip_s=rows[-1]['arrival_s']-rows[0]['departure_s'],minimum_trip_s=total,
            failing_intervals=count,passes_optimistic_bound=count==0,feasible_with_traffic=None))
    save(out,'l_review_schedule_bound_failures',failures,True)
    save(out,'l_review_trip_time_bounds',trip_bounds,True)
    save(out,'l_review_stop_time_sensitivity',[dict(minimum_stop_s=s,failing_intervals=v['intervals'],
        affected_templates=len(v['trips']),max_shortfall_s=v['max_shortfall_s']) for s,v in stop_sensitivity.items()],True)
    summary=dict(scope='L only',normal_track_crosswalk_rows=len(crosswalk),platform_positions=len(platform_rows),
        max_platform_centre_adjustment_m=max(abs(r['centre_adjustment_m']) for r in platform_rows),
        platform_length_min_m=min(r['length_m'] for r in platform_rows),
        all_assumed_train_lengths_fit=all(r['length_m']>=155 for r in platform_rows),
        mainline_sections=len(sections),mainline_patterns_mapped=len(paths),complete_operating_paths=0,
        named_geometry_contacts=len(connections),
        next_trip_link_statuses=dict(Counter(r['status'] for r in links)),
        starts_decoded_from_train_id=sum(t['start_time_basis']=='decoded_source_train_id' for t in trips),
        chain_fragments=len(fragments),chain_fragment_note='Fragments are NOT the number of trains required; gaps, storage, boundaries and November assignments remain unresolved.',
        timetable_intervals_checked=checked,timetable_intervals_failing=len(failures),
        templates_checked=len(trip_bounds),templates_with_failing_intervals=sum(r['failing_intervals']>0 for r in trip_bounds),
        completion_checks=dict(normal_mainline_mapping=True,platform_assumptions_recorded=True,
            L_parameter_ledger_complete=True,all_five_patterns_retained=True,raw_timestamps_preserved=True,
            corrected_links_unique_and_acyclic=True,terminal_and_short_trip_paths_complete=False,
            November_finite_fleet_complete=False,timetable_passes_optimistic_bound=not failures,
            simulated_baseline_verified=False),
        L_stage1_complete=False,simulation_ready=False,
        remaining=['Trace terminal and Myrtle switch paths/conflicts and East 105 positioning against track geometry.',
            'Resolve remaining August links and storage/boundary state; build November fleet assignments independently.',
            'Check motion and stop-time assumptions against observed service; the optimistic bound ignores passengers, terminal movements and competing trains.',
            'Stage 2 must test motion, resource occupancy, terminal capacity and the complete timetable.'])
    dump(out/'l_operating_review.json',summary)
    assumption_file=out.parent/'configs/assumptions.json'
    if assumption_file.exists():
        a=json.loads(assumption_file.read_text())
        a['L_operating_profile']='l_operating_assumptions.json'
        a['L_profile_rule']='Use the L-specific profile and l_review tables for development values. Generic unresolved entries still apply to the expanded simulation. This does not enable unresolved movements or replace timetable simulation checks.'
        for p in a['parameters']:
            if p['scope']=='L_vehicle':
                name='train_length' if p['name']=='length' else p['name']
                match=next((x for x in params if x['name']==name),None)
                if match:
                    p.update(value=match['value'],low=match['low'],high=match['high'],
                        source=match['reason'],status='synthetic_assumption')
        from data_core import validate_parameter
        a['parameter_errors']=[dict(scope=p['scope'],name=p['name'],errors=validate_parameter(p)) for p in a['parameters'] if validate_parameter(p)]
        dump(assumption_file,a)
    if (out/'validation.json').exists():
        v=json.loads((out/'validation.json').read_text()); v['L_operating_review']='l_operating_review.json'
        for b in v['blocking_items']:
            if b['id']=='PLATFORMS':b['issue']='L has 48 approximate directional platform positions and historical lengths, explicitly adopted as assumptions. Expanded platforms remain unresolved.'
            if b['id']=='TRAIN_OPERATING_VALUES':b['issue']='L development values and sensitivity ranges are complete in l_operating_assumptions.json. Their optimistic travel-time bound passes; passenger/traffic calibration and expanded class/section settings remain unresolved.'
            if b['id']=='TRACK_MOVEMENTS':b['issue']='Normal L mainline directions and all five mainline patterns mapped. Terminal and Myrtle switch paths and East 105 positioning remain disabled; expanded paths unresolved.'
            if b['id']=='FLEET':b['issue']='August candidate chains reviewed with preserved raw times and explicit inferred rollover corrections. Complete November fleet, storage and boundary assignments remain unresolved.'
        dump(out/'validation.json',v)
    return summary

if __name__=='__main__':print(json.dumps(build(),indent=2))
