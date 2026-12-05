"""Compile geometry-backed sections without fabricating switch connections.

Physical resource IDs come from the GIS, never passenger service names. This
build narrows review to platforms and connectors that lack unique evidence.
Even a continuous geometry path still needs stopping positions, operating
parameters and prescribed movements before simulation is enabled.
"""
import argparse,hashlib,json
from collections import defaultdict,Counter
from pathlib import Path
import pyarrow as pa
import pyarrow.parquet as pq
import shapely
from shapely.geometry import Point
from review_expanded_tracks import matches

ROOT=Path(__file__).resolve().parents[1]


def endpoint_connections(a,b,tolerance=1e-6):
    """Return all endpoint contacts in native units, never interior crossings."""
    found=set()
    if a.has_z!=b.has_z:return []
    for first,second,reverse in ((a,b,False),(b,a,True)):
        for offset in (0,first.length):
            point=first.interpolate(offset);other_offset=second.project(point)
            other=second.interpolate(other_offset)
            if point.distance(other)>tolerance:continue
            if point.has_z and abs(point.z-other.z)>tolerance:continue
            pair=(other_offset,offset) if reverse else (offset,other_offset)
            found.add(tuple(round(x,6) for x in pair))
    return sorted(found)


def endpoint_connection(a,b,tolerance=1e-6):
    """Compatibility helper for callers that require a unique contact."""
    found=endpoint_connections(a,b,tolerance)
    return found[0] if len(found)==1 else None


def compile_evidence(patterns,usage,candidates,trip_evidence=None,aliases=(),station_chains=None):
    nearby=defaultdict(list);labels=defaultdict(set);trip_index=defaultdict(list)
    alias_map={}
    for a in aliases:
        key=(a['service'],a['station_id'],a['source_track'])
        if key in alias_map or not a.get('evidence'):raise ValueError('Unique evidenced track aliases required')
        alias_map[key]=a['physical_route_id']
    for t in trip_evidence or ():
        if t['trip_type']=='0':trip_index[t['service'],tuple(t['passenger_stops'])].append(t)
    for r in candidates:nearby[r['station_id']].append(r)
    for r in usage:
        if r['trip_type']=='0' and r['revenue_service']=='1' and r['location_kind']=='passenger_station' and r['source_track']:
            labels[r['service'],r['station_id'],r['direction']].add(r['source_track'])
    locations={};platforms=[];resources={};sections={};paths=[]
    for p in sorted(patterns,key=lambda p:p['pattern_id']):
        resolved=[];issues=[]
        matched=trip_index[p['service'],tuple(s[:-1] for s in p['stop_ids'])]
        pattern_labels=defaultdict(set)
        for t in matched:
            for station,track in zip(t['locations'],t['tracks']):
                if station in t['passenger_stops']:pattern_labels[station].add(track)
        for stop in p['stop_ids']:
            station,direction=stop[:-1],stop[-1]
            observed=labels.get((p['service'],station,direction),set()) if trip_evidence is None else pattern_labels[station]
            key=(p['service'],station,direction,tuple(sorted(observed)))
            if key not in locations:
                found={};unmatched=[];ambiguous=[]
                for label in sorted(observed):
                    alias=alias_map.get((p['service'],station,label))
                    options=[c for c in nearby[station] if label and
                        (c['physical_route_id']==alias if alias else matches(label,c['physical_route_id'],p['service']))]
                    if len(options)>1 and station_chains and station in station_chains and not alias:
                        options=[c for c in options if c['physical_route_id'].rsplit('-',1)[0] in station_chains[station]]
                    if not options:unmatched.append(label)
                    elif len(options)!=1:ambiguous.append(label)
                    for c in options:found[c['part_id']]=c
                chosen=next(iter(found.values())) if len(found)==1 and not unmatched and not ambiguous else None
                row=dict(service=p['service'],platform_id=stop,source_track_labels=sorted(observed),
                    candidate_parts=sorted(found),unmatched_labels=unmatched,ambiguous_labels=ambiguous,
                    part_id=chosen['part_id'] if chosen else None,
                    station_centre_offset_m=chosen['offset_along_geometry_m'] if chosen else None,
                    status='unique_historical_location' if chosen else 'requires_review',
                    stopping_position_approved=False)
                locations[key]=row;platforms.append(row)
            row=locations[key];resolved.append(row)
            if row['part_id'] is None:issues.append(dict(platform=stop,reason='platform_track_requires_review'))
        section_ids=[]
        for a,b in zip(resolved,resolved[1:]):
            if a['part_id'] is None or b['part_id'] is None:continue
            if a['part_id']!=b['part_id']:
                issues.append(dict(from_platform=a['platform_id'],to_platform=b['platform_id'],
                    from_part=a['part_id'],to_part=b['part_id'],reason='connector_path_requires_review'));continue
            start,end=a['station_centre_offset_m'],b['station_centre_offset_m']
            if abs(end-start)<1e-6:
                issues.append(dict(from_platform=a['platform_id'],to_platform=b['platform_id'],reason='zero_length_section'));continue
            part=a['part_id'];resources[part]=dict(resource_id=part,geometry_part_id=part)
            sid=hashlib.sha256(json.dumps([part,start,end]).encode()).hexdigest()[:24]
            if sid not in sections:sections[sid]=dict(section_id=sid,resource_id=part,from_m=start,to_m=end,
                length_m=abs(end-start),services=set(),status='geometry_evidence_not_authorized_movement')
            sections[sid]['services'].add(p['service']);section_ids.append(sid)
        paths.append(dict(pattern_id=p['pattern_id'],service=p['service'],platform_ids=p['stop_ids'],
            platform_locations=resolved,
            section_ids=section_ids,issues=issues,continuous_geometry=not issues,
            matched_working_trips=sorted(t['id'] for t in matched),
            approved_for_simulation=False))
    return dict(platforms=sorted(platforms,key=lambda r:(r['service'],r['platform_id'])),
        resources=sorted(resources.values(),key=lambda r:r['resource_id']),
        sections=[dict(s,services=sorted(s['services'])) for _,s in sorted(sections.items())],
        paths=paths,simulation_ready=False)


def compile_variants(patterns,usage,candidates,trip_evidence,aliases=(),station_chains=None):
    """Keep observed whole-trip track choices separate, never mix their stops."""
    index=defaultdict(list)
    for trip in trip_evidence:
        if trip['trip_type']=='0':index[trip['service'],tuple(trip['passenger_stops'])].append(trip)
    aggregate=dict(platforms={},resources={},sections={},paths=[],simulation_ready=False)
    for pattern in sorted(patterns,key=lambda p:p['pattern_id']):
        variants=defaultdict(list)
        for trip in index[pattern['service'],tuple(s[:-1] for s in pattern['stop_ids'])]:
            # Include non-revenue control points too; distinct intervening
            # paths must not be merged merely because station tracks agree.
            key=tuple(zip(trip['locations'],trip['tracks']))
            variants[key].append(trip)
        if not variants:variants[()]=[]
        for key,trips in sorted(variants.items()):
            result=compile_evidence([pattern],usage,candidates,trip_evidence=trips,aliases=aliases,station_chains=station_chains)
            for row in result['platforms']:
                k=(row['service'],row['platform_id'],tuple(row['source_track_labels']))
                aggregate['platforms'][k]=row
            for row in result['resources']:aggregate['resources'][row['resource_id']]=row
            for row in result['sections']:
                existing=aggregate['sections'].get(row['section_id'])
                if existing:existing['services']=sorted(set(existing['services'])|set(row['services']))
                else:aggregate['sections'][row['section_id']]=row
            for row in result['paths']:
                row['variant_id']=hashlib.sha256(json.dumps([pattern['pattern_id'],key]).encode()).hexdigest()[:24]
                row['historical_track_sequence']=[dict(location=s,track=t) for s,t in key]
                aggregate['paths'].append(row)
    for field in ('platforms','resources','sections'):aggregate[field]=[v for _,v in sorted(aggregate[field].items())]
    return aggregate


def build(working,candidates,output,alias_file=None,station_crosswalk=None):
    output.mkdir(parents=True,exist_ok=False)
    inputs=[ROOT/'data/service_patterns.parquet',working/'track_usage.parquet',candidates]
    patterns,usage,nearby=(pq.read_table(p).to_pylist() for p in inputs)
    inputs.extend([Path(__file__),Path(__file__).with_name('review_expanded_tracks.py')])
    # L already has explicitly reviewed aliases and calibrated stopping points.
    # Never replace those with this conservative historical matching exercise.
    trip_file=working/'trip_evidence.parquet';inputs.append(trip_file)
    aliases=[]
    if alias_file:
        inputs.append(alias_file);aliases=json.loads(alias_file.read_text())['aliases']
    station_chains=None
    if station_crosswalk:
        inputs.append(station_crosswalk);station_chains=json.loads(station_crosswalk.read_text())['station_chains']
    result=compile_variants([p for p in patterns if p['service']!='L'],usage,nearby,
        trip_evidence=pq.read_table(trip_file).to_pylist(),aliases=aliases,station_chains=station_chains)
    for key in ('platforms','resources','sections','paths'):
        pq.write_table(pa.Table.from_pylist(result[key]),output/(key+'.parquet'),compression='zstd')
    report=dict(scope='18 connecting services; frozen L paths reused separately',patterns=len({r['pattern_id'] for r in result['paths']}),path_variants=len(result['paths']),continuous_same_track_variants=sum(r['continuous_geometry'] for r in result['paths']),
        platform_locations=len(result['platforms']),unique_platform_locations=sum(r['part_id'] is not None for r in result['platforms']),
        patterns_with_exact_working_stop_sequence=len({p['pattern_id'] for p in result['paths'] if p['matched_working_trips']}),
        physical_resources=len(result['resources']),geometry_sections=len(result['sections']),
        shared_sections=sum(len(r['services'])>1 for r in result['sections']),
        unresolved_by_service={s:dict(Counter(i['reason'] for p in result['paths'] if p['service']==s for i in p['issues']))
            for s in sorted({p['service'] for p in result['paths']})},
        source_sha256={str(p):hashlib.sha256(p.read_bytes()).hexdigest() for p in inputs},simulation_ready=False,
        remaining='Resolve explicit platform/connector issues; review stopping positions, operating settings, turnbacks and storage before enabling these paths')
    (output/'coverage.json').write_text(json.dumps(report,indent=2));print(json.dumps({k:v for k,v in report.items() if k!='source_sha256'},indent=2))
    return report


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--working',type=Path,required=True)
    p.add_argument('--candidates',type=Path,required=True);p.add_argument('--output-dir',type=Path,required=True)
    p.add_argument('--aliases',type=Path)
    p.add_argument('--station-crosswalk',type=Path)
    a=p.parse_args();build(a.working,a.candidates,a.output_dir,a.aliases,a.station_crosswalk)
