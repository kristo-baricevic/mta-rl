"""Rebuild the Stage 1 audit bundle from the immutable local archive.

Exit 0 means the audit ran, not that the inputs are ready for simulation.
--require-ready fails closed when operational questions remain.
"""
import argparse, csv, hashlib, io, json, sys, zipfile, warnings
from pathlib import Path
from collections import defaultdict, Counter
from datetime import date, timedelta
import pyarrow as pa
import pyarrow.parquet as pq
import pyogrio, shapely
from shapely.geometry import Point, mapping
from pyproj import Transformer
from data_core import *

ROOT=Path(__file__).resolve().parents[1]

def sha(path):
    h=hashlib.sha256()
    with open(path,'rb') as f:
        for b in iter(lambda:f.read(1024*1024),b''): h.update(b)
    return h.hexdigest()

def dump(path, obj):
    path.write_text(json.dumps(obj,indent=2,sort_keys=True,default=str)+'\n')

def table(out,name,rows,csv_copy=False):
    pq.write_table(pa.Table.from_pylist(rows),out/f'{name}.parquet',compression='zstd')
    if csv_copy and rows:
        with (out/f'{name}.csv').open('w',newline='') as f:
            w=csv.DictWriter(f,fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)

def read_gtfs(z,name):
    with z.open(name) as f:
        return list(csv.DictReader(io.TextIOWrapper(f,encoding='utf-8-sig')))

def build(archive,out):
    out.mkdir(parents=True,exist_ok=True)
    used=['research_evidence/regular_gtfs.zip','research_evidence/supplemented_gtfs.zip',
          'research_evidence/regular_gtfs_manifest.json','research_evidence/supplemented_gtfs_manifest.json',
          'research_modern_l/mta_lrs.zip','research_modern_l/mta_lrs_metadata.json',
          'research_modern_l/downloads.json','research_modern_l/mta_canarsie_tracks.geojson']
    used += [str(p.relative_to(archive)) for p in sorted((archive/'research_modern_l/Subways_Track_LRS.gdb').iterdir()) if p.is_file()]
    dump(out/'source_manifest.json',{'archive_root':str(archive),'files':[{'path':p,'bytes':(archive/p).stat().st_size,'sha256':sha(archive/p)} for p in used],
        'schedule_source':'regular_gtfs.zip; already includes long-term supplements; no General Orders applied a second time',
        'track_source':'dyuj-5if7, May 2026 asset; not a claim of November as-built accuracy',
        'gtfs_reference':'https://gtfs.org/documentation/schedule/reference/',
        'source_urls':{'regular':'https://rrgtfsfeeds.s3.amazonaws.com/gtfs_subway.zip','tracks':'https://data.ny.gov/d/dyuj-5if7'},
        'retrieval_records':'Original *_manifest.json and downloads.json retained in archive; this build makes no new feed download.'})
    z=zipfile.ZipFile(archive/'research_evidence/regular_gtfs.zip')
    feed=read_gtfs(z,'feed_info.txt')[0]; calendar=read_gtfs(z,'calendar.txt'); exceptions=read_gtfs(z,'calendar_dates.txt')
    routes=read_gtfs(z,'routes.txt'); stops=read_gtfs(z,'stops.txt'); stop_by={r['stop_id']:r for r in stops}
    all_trips=read_gtfs(z,'trips.txt'); all_times=read_gtfs(z,'stop_times.txt')
    selected=[r for r in all_trips if service_name(r['route_id']) in SERVICES]
    by_trip={r['trip_id']:r for r in selected}; times=defaultdict(list); parent_services=defaultdict(set)
    all_trip_by={r['trip_id']:r for r in all_trips}; errors=[]
    if len(by_trip)!=len(selected): errors.append('Duplicate source trip IDs')
    for r in all_times:
        sid=r['stop_id']; t=all_trip_by.get(r['trip_id'])
        if sid not in stop_by or t is None:
            errors.append(f'Bad stop or trip reference: {r}'); continue
        parent=stop_by[sid]['parent_station'] or sid
        parent_services[parent].add(service_name(t['route_id']))
        if r['trip_id'] in by_trip: times[r['trip_id']].append(r)
    templates=[]; normalized_times=[]; patterns={}; pattern_rows=[]; l_ids=set(); l_dirs=defaultdict(set)
    for t in selected:
        tid=t['trip_id']; rows=sorted(times[tid],key=lambda r:int(r['stop_sequence']))
        if not rows: errors.append(f'No stops: {tid}'); continue
        for err in validate_times(rows): errors.append(f'{tid}: {err}')
        service=service_name(t['route_id']); stop_ids=[r['stop_id'] for r in rows]
        pattern_key=(t['route_id'],t['direction_id'],t['shape_id'],tuple(stop_ids))
        if pattern_key not in patterns:
            pid='p_'+hashlib.sha256(json.dumps(pattern_key).encode()).hexdigest()[:16]; patterns[pattern_key]=pid
            pattern_rows.append({'pattern_id':pid,'service':service,'source_route_id':t['route_id'],
                'direction_id':t['direction_id'],'shape_id':t['shape_id'],'stop_ids':stop_ids,
                'station_ids':[stop_by[s]['parent_station'] or s for s in stop_ids],
                'physical_path_status':'unresolved','physical_route_ids':[]})
        pid=patterns[pattern_key]
        templates.append({**t,'service':service,'pattern_id':pid,'first_departure_s':parse_time(rows[0]['departure_time']),
            'last_arrival_s':parse_time(rows[-1]['arrival_time']),'stop_count':len(rows)})
        for r in rows:
            normalized_times.append({**r,'stop_sequence':int(r['stop_sequence']),
                'arrival_s':parse_time(r['arrival_time']),'departure_s':parse_time(r['departure_time'])})
        if service=='L':
            l_ids.update(stop_by[s]['parent_station'] for s in stop_ids)
            l_dirs[t['direction_id']].update(stop_by[s]['parent_station'] for s in stop_ids)
    del all_times
    table(out,'trip_templates',templates)
    table(out,'stop_times',normalized_times)
    table(out,'service_patterns',pattern_rows)
    table(out,'stops',stops,True); table(out,'calendar',calendar,True); table(out,'calendar_dates',exceptions,True)
    table(out,'routes',[{**r,'service':service_name(r['route_id'])} for r in routes if service_name(r['route_id']) in SERVICES],True)
    dump(out/'feed_info.json',feed)
    # Keep schedule shapes for passenger-service maps only, never as track geometry.
    shape_ids={t['shape_id'] for t in templates}; shapes=[r for r in read_gtfs(z,'shapes.txt') if r['shape_id'] in shape_ids]
    missing_shapes=shape_ids-{r['shape_id'] for r in shapes}
    if missing_shapes: errors.append(f'Missing shapes: {sorted(missing_shapes)}')
    table(out,'service_shapes',shapes)
    # A development date window, not a final test split. Feed-wide calendar coverage retained below.
    start=date(2026,11,16); dates=[start+timedelta(days=i) for i in range(28)]
    instances=[]; date_counts=[]
    feed_start=date.fromisoformat(f"{feed['feed_start_date'][:4]}-{feed['feed_start_date'][4:6]}-{feed['feed_start_date'][6:]}")
    feed_end=date.fromisoformat(f"{feed['feed_end_date'][:4]}-{feed['feed_end_date'][4:6]}-{feed['feed_end_date'][6:]}")
    for d in (feed_start+timedelta(days=i) for i in range((feed_end-feed_start).days+1)):
        active=active_services(d,calendar,exceptions); counts=Counter(t['service'] for t in templates if t['service_id'] in active)
        date_counts.extend({'service_date':d.isoformat(),'service':s,'trips':counts[s]} for s in SERVICES)
        if d not in dates: continue
        epoch=service_epoch(d)
        for t in templates:
            if t['service_id'] not in active: continue
            instances.append({'instance_id':trip_key(d,t['trip_id']),'service_date':d.isoformat(),
                'source_trip_id':t['trip_id'],'source_route_id':t['route_id'],'service':t['service'],
                'service_id':t['service_id'],'pattern_id':t['pattern_id'],'service_epoch_utc_s':epoch,
                'departure_utc_s':epoch+t['first_departure_s'],'arrival_utc_s':epoch+t['last_arrival_s']})
    table(out,'trip_instances_28day',instances)
    table(out,'daily_service_counts',date_counts,True)
    transfers=read_gtfs(z,'transfers.txt'); link_rows=[]
    for r in transfers:
        a,b=r['from_stop_id'],r['to_stop_id']
        if a==b or not (a in l_ids or b in l_ids): continue
        if r['transfer_type']=='3': continue
        minimum=int(r['min_transfer_time']) if r['min_transfer_time'] else None
        link_rows.append({'from_station':a,'to_station':b,'from_name':stop_by[a]['stop_name'],
            'to_name':stop_by[b]['stop_name'],'from_services':sorted(parent_services[a]),'to_services':sorted(parent_services[b]),
            'transfer_type':int(r['transfer_type']),'source_min_transfer_s':minimum,
            'walking_low_s':minimum,'walking_base_s':None if minimum is None else 1.5*minimum,
            'walking_high_s':None if minimum is None else 2*minimum,
            'walking_status':'synthetic_assumption_not_measured','link_kind':'passenger_only',
            'train_movement_allowed':False,'source':'regular_gtfs.zip/transfers.txt'})
    table(out,'direct_l_transfers',link_rows,True)
    table(out,'all_selected_transfers',[r for r in transfers if parent_services[r['from_stop_id']] & set(SERVICES) and parent_services[r['to_stop_id']] & set(SERVICES)],True)
    direct=sorted(set().union(*(parent_services[r['to_station']] for r in link_rows if r['from_station'] in l_ids)) - {'L'})
    l_stations=[{**stop_by[s],'connecting_services':sorted(set().union(*(parent_services[r['to_station']] for r in link_rows if r['from_station']==s)) - {'L'})} for s in sorted(l_ids)]
    table(out,'l_stations',l_stations,True)
    service_coverage={s:{'source_route_ids':sorted({t['route_id'] for t in templates if t['service']==s}),
        'trip_templates':sum(t['service']==s for t in templates),
        'patterns':sum(p['service']==s for p in pattern_rows),
        'stations':len({sid for p in pattern_rows if p['service']==s for sid in p['station_ids']}),
        'direction_ids':sorted({t['direction_id'] for t in templates if t['service']==s}),
        'calendar_service_ids':sorted({t['service_id'] for t in templates if t['service']==s}),
        'physical_paths_reviewed':False} for s in SERVICES}
    coverage={'l_station_count':len(l_ids),'l_direction_counts':{d:len(s) for d,s in l_dirs.items()},
        'services':service_coverage,'direct_l_connected_services':direct,'directed_transfer_links':len(link_rows),
        'development_dates':[dates[0].isoformat(),dates[-1].isoformat()],
        'final_test_dates':'not selected; this window is inspected development data',
        'trip_templates':len(templates),'stop_time_rows':len(normalized_times),'trip_instances_28day':len(instances),
        'all_service_patterns':len(pattern_rows),'source_trip_templates_total':len(all_trips)}
    dump(out/'coverage.json',coverage)
    supplement=zipfile.ZipFile(archive/'research_evidence/supplemented_gtfs.zip')
    dump(out/'supplement_comparison.json',{'regular_feed':feed,'supplemented_feed':read_gtfs(supplement,'feed_info.txt'),
        'regular_trip_count':len(all_trips),'supplemented_trip_count':len(read_gtfs(supplement,'trips.txt')),
        'selection':'Use regular feed only; do not merge conflicting trip identities or apply GO samples as extra changes.'})
    print(f'Schedules: {len(templates)} templates, {len(instances)} dated trips, {len(pattern_rows)} patterns; {len(errors)} errors',flush=True)
    geometry_result=build_geometry(archive,out,l_stations)
    station_candidates=pq.read_table(out/'station_track_candidates.parquet').to_pylist()
    offsets={(r['station_id'],r['physical_route_id']):r['offset_along_geometry_m'] for r in station_candidates}
    path_candidates=[]
    for p in pattern_rows:
        if p['service']!='L': continue
        for track in ('BMT-Q-1','BMT-Q-2'):
            values=[offsets.get((s,track)) for s in p['station_ids']]
            complete=all(v is not None for v in values)
            diffs=[b-a for a,b in zip(values,values[1:])] if complete else []
            path_candidates.append({'pattern_id':p['pattern_id'],'direction_id':p['direction_id'],
                'physical_route_id':track,'station_ids':p['station_ids'],'offsets_m':values,
                'all_stations_present':complete,'station_order_monotonic':bool(diffs) and (all(d>0 for d in diffs) or all(d<0 for d in diffs)),
                'approved_for_simulation':False,'reason':'Stop ordering checked; direction, stopping position and terminal movements unreviewed'})
    table(out,'l_path_candidates',path_candidates)
    section_candidates=[]
    for track in ('BMT-Q-1','BMT-Q-2'):
        for a,b in zip(l_stations,l_stations[1:]):
            x,y=offsets[(a['stop_id'],track)],offsets[(b['stop_id'],track)]
            section_candidates.append({'physical_route_id':track,'from_station':a['stop_id'],'to_station':b['stop_id'],
                'from_offset_m':x,'to_offset_m':y,'length_m':abs(y-x),'status':'geometric_candidate_not_occupancy_resource'})
    table(out,'l_section_candidates',section_candidates,True)
    blockers=[
        {'id':'TRACK_MOVEMENTS','scope':'L and expanded','issue':'Physical track directions, switch movements, terminal reversals and conflicts are not approved by this geometry file.',
         'next_action':'Review main-track direction and terminal paths against dated track/operating evidence; record explicit permitted movements before any train simulation.'},
        {'id':'PLATFORMS','scope':'L and expanded','issue':'GTFS gives shared station coordinates, not track-side stopping positions or platform lengths.',
         'next_action':'Review station-to-track candidates; select stopping positions and platform lengths with source or explicit research assumptions.'},
        {'id':'EXPANDED_PATHS','scope':'expanded','issue':'All service patterns are retained, but none has a reviewed physical-track path. Shared-track and background-service boundaries remain unresolved.',
         'next_action':'Map every pattern onto physical track resources, including express/local and terminal branches; audit B/D/7/shuttle background movements where they share included tracks.'},
        {'id':'TRAIN_OPERATING_VALUES','scope':'L and expanded','issue':'Vehicle dimensions/capacity, speeds, braking, boarding and terminal preparation settings are not complete per class/section.',
         'next_action':'Populate the parameter ledger with sources or labeled assumptions and low/base/high values; reject missing parameters before simulator use.'},
        {'id':'FLEET','scope':'L and expanded','issue':'No block_id or actual vehicle-to-trip assignments in this feed.',
         'next_action':'Stage 2 must construct a finite fleet plan with feasible terminal times, storage and starting positions; do not spawn a new train per trip.'}]
    validation={'schedule_errors':errors,'source_tables_valid':not errors,'simulation_ready':False,'stage_1_complete':False,
        'blocking_items':blockers,'missing_source_fields':{'pathways_txt':'pathways.txt' not in z.namelist(),'block_id':'block_id' not in all_trips[0]},
        'time_rule':'GTFS elapsed seconds from local noon minus 12 hours; America/New_York; retain service date for times above 24:00.',
        'geometry':geometry_result,
        'no_passenger_link_used_as_track':True,'no_geometric_crossing_auto_connected':True,
        'warnings':['Measured passenger demand and measured walking times are not available in this selected source bundle.',
                    'Schedule arrival/departure times are planning data, not measured train performance.',
                    'This audit did not validate actual signal/CBTC rules or operating safety.']}
    dump(out/'validation.json',validation)
    build_assumptions(out.parent,link_rows,blockers)
    if (ROOT/'sources_20261121/stations.json').exists():
        from integrate_supplement import build as supplement
        supplement(out)
        from review_l_operations import build as review_l
        review_l(out)
        from finish_l_inputs import build as finish_l
        finish_l(out)
        validation=json.loads((out/'validation.json').read_text())
    return validation

def build_geometry(archive,out,l_stations):
    gdb=archive/'research_modern_l/Subways_Track_LRS.gdb'
    caught=[]
    with warnings.catch_warnings(record=True) as ws:
        warnings.simplefilter('always')
        meta,tracks=pyogrio.read_arrow(gdb,layer='DOS_Track_Network')
        _,seq=pyogrio.read_arrow(gdb,layer='DOS_Track_CL_Sequence')
        _,cal=pyogrio.read_arrow(gdb,layer='DOS_Track_CalibrationPt')
        caught=[str(w.message) for w in ws]
    if meta['crs']!='EPSG:2263': raise ValueError(f"Unexpected CRS: {meta['crs']}")
    # GDAL's dictionary columns can encode NULL as a dictionary member; decode before Parquet.
    for name,t in [('all_physical_tracks_native',tracks),('all_centerline_sequence',seq),('all_calibration_points_native',cal)]:
        decoded=t.cast(pa.schema([pa.field(f.name,f.type.value_type if pa.types.is_dictionary(f.type) else f.type,metadata=f.metadata) for f in t.schema]))
        pq.write_table(decoded,out/f'{name}.parquet',compression='zstd')
    ll=Transformer.from_crs(2263,4326,always_xy=True); xy=Transformer.from_crs(4326,2263,always_xy=True)
    all_parts=[]; l_parts=[]; features=[]; raw_rows=tracks.to_pylist(); m_count=0
    # Match the archived selection, then add a full-system boundary candidate audit below.
    archive_selection=json.loads((archive/'research_modern_l/mta_canarsie_tracks.geojson').read_text())
    selected_ids={f['properties']['RouteId'] for f in archive_selection['features']}
    for r in raw_rows:
        g=shapely.from_wkb(r['SHAPE']); rid=r['RouteId']; m_count+=int(g.has_m)
        for i,part in enumerate(geometry_parts(g)):
            record={'part_id':f'{rid}::part{i}','physical_route_id':rid,'part_index':i,
                'length_m':survey_feet_to_m(part.length),'source_from_station_ft':r['From_Station'],
                'source_to_station_ft':r['To_Station'],'direction_status':'unresolved',
                'source_crs':'EPSG:2263','wkb_native':shapely.to_wkb(part,output_dimension=4),
                'has_m':part.has_m,'has_z':part.has_z}
            all_parts.append((record,shapely.force_2d(part)))
            if rid not in selected_ids: continue
            l_parts.append(record)
            props={k:v for k,v in record.items() if k!='wkb_native'}
            features.append({'type':'Feature','properties':props,'geometry':mapping(shapely.transform(shapely.force_2d(part),ll.transform,interleaved=False))})
    table(out,'l_track_parts',l_parts)
    dump(out/'l_track_parts.geojson',{'type':'FeatureCollection','features':features})
    table(out,'all_track_parts',[r for r,g in all_parts])
    # Survey station centres against BOTH main tracks; a nearest-track guess cannot choose direction.
    main=[(r,g) for r,g in all_parts if r['physical_route_id'] in ('BMT-Q-1','BMT-Q-2')]
    candidates=[]
    for s in l_stations:
        p=Point(*xy.transform(float(s['stop_lon']),float(s['stop_lat'])))
        for r,g in main:
            d=g.project(p); q=g.interpolate(d); lon,lat=ll.transform(q.x,q.y)
            candidates.append({'station_id':s['stop_id'],'station_name':s['stop_name'],
                'physical_route_id':r['physical_route_id'],'part_id':r['part_id'],
                'offset_along_geometry_m':survey_feet_to_m(d),'station_centre_distance_m':survey_feet_to_m(p.distance(q)),
                'candidate_lon':lon,'candidate_lat':lat,'direction_id':None,'platform_length_m':None,
                'review_status':'candidate_not_approved','position_source':'projection of GTFS station centre; not a platform survey'})
    table(out,'station_track_candidates',candidates,True)
    # Candidate contacts include endpoint-to-interior joins, not just endpoint pairs.
    candidates2=endpoint_contacts([(r['part_id'],g) for r,g in all_parts],{r['part_id'] for r in l_parts},10,1200/3937)
    table(out,'endpoint_candidates',candidates2,True)
    return {'physical_track_records':len(raw_rows),'centerline_sequence_rows':len(seq),'calibration_points':len(cal),
        'l_extract_track_records':len(selected_ids),'l_extract_parts':len(l_parts),
        'q_track_records':sum(r['RouteId'].startswith('BMT-Q-') for r in raw_rows),
        'q_calibration_points':sum(r['RouteId'].startswith('BMT-Q-') for r in cal.to_pylist()),
        'q_sequence_rows':sum(r['RouteId'].startswith('BMT-Q-') for r in seq.to_pylist()),
        'station_track_candidates':len(candidates),'max_station_centre_distance_m':max(r['station_centre_distance_m'] for r in candidates),
        'endpoint_candidates':len(candidates2),'external_endpoint_candidates':sum(r['outside_l_extract'] for r in candidates2),
        'geometry_has_m_records':m_count,'reader_warnings':sorted(set(caught)),
        'ordinate_note':'Arrow WKB read and Shapely has_m checked; native WKB retained separately. Map GeoJSON deliberately 2D. No claim of full ArcGIS LRS behavior.',
        'length_rule':'geometric XY length in US survey feet converted by 1200/3937; never To_Station minus From_Station'}

def build_assumptions(root,links,blockers):
    (root/'configs').mkdir(parents=True,exist_ok=True)
    parameters=[]
    for scope in ['L_vehicle','expanded_per_vehicle_class']:
        for name,unit in [('length','m'),('capacity','people'),('car_count','cars'),('acceleration','m/s2'),('braking','m/s2'),('boarding_rate','people/s'),('alighting_rate','people/s')]:
            parameters.append({'scope':scope,'name':name,'unit':unit,'value':None,'low':None,'high':None,'source':None,'status':'unresolved'})
    for name,unit in [('section_speed_limit','m/s'),('protection_margin','m'),('platform_length','m'),('minimum_stop_time','s'),('terminal_preparation','s')]:
        parameters.append({'scope':'each_applicable_section_or_station','name':name,'unit':unit,'value':None,'low':None,'high':None,'source':None,'status':'unresolved'})
    parameters.extend([
        {'scope':'passenger_demand','name':'nominal_origin_capacity_fraction','unit':'fraction','value':.5,'low':.2,'high':.8,'source':'reviewed project plan; synthetic demand','status':'synthetic_assumption'},
        {'scope':'walking','name':'GTFS_minimum_multiplier','unit':'multiplier','value':1.5,'low':1,'high':2,'source':'Stage 1 proposed sensitivity settings, not measured walks','status':'synthetic_assumption'}])
    dump(root/'configs/assumptions.json',{'status':'incomplete_do_not_simulate','parameters':parameters,
        'parameter_errors':[{'scope':p['scope'],'name':p['name'],'errors':validate_parameter(p)} for p in parameters if validate_parameter(p)],
        'passengers':{'status':'synthetic_proposal_not_generated','seed':20261121,
            'generation_rule':'Once vehicle capacity and timetable feasibility are set: Poisson arrivals per origin/time bin using a fixed demand stream; split origin demand 50/50 between direct L trips and one-transfer L-related journeys in the base scenario, vary transfer fraction 0/0.5/1. Enumerate feasible itineraries with zero or one transfer and scheduled onward service; choose uniformly among those itineraries. Include both L-to-other and other-to-L journeys. Record rates, destination weights, intended onward trip and random seed before paired runs.',
            'walking_rule':'Use the low/base/high times in direct_l_transfers as three separate deterministic sensitivity settings initially. These substitute for missing measurements; GTFS minimum is not measured walking time. Do not add minimum transfer time again after the modeled walk.',
            'capacity_rule':'Set rates from declared origin train capacity per hour; do not use observed outcomes to change demand between control methods.',
            'measurement_limit':'No observed time-of-day origin-destination demand or transfer volumes in this bundle.'},
        'fleet':'No block_id: construct feasible finite assignments in Stage 2; never treat each trip as a new train.',
        'track_rule':'No candidate connection is permitted until explicitly reviewed; no passenger link creates track connectivity.'})

if __name__=='__main__':
    parser=argparse.ArgumentParser(); parser.add_argument('--archive',type=Path,default=Path('/Users/kristo/Repos/MTA_RL'))
    parser.add_argument('--output',type=Path,default=ROOT/'data'); parser.add_argument('--require-ready',action='store_true')
    args=parser.parse_args(); result=build(args.archive,args.output)
    print(json.dumps({'source_tables_valid':result['source_tables_valid'],'simulation_ready':result['simulation_ready'],
                      'blocking_items':[r['id'] for r in result['blocking_items']]}))
    if result['schedule_errors']: sys.exit(1)
    if args.require_ready and not result['simulation_ready']: sys.exit(2)
