"""Rebuild the supplemental evidence tables offline; never approve operating paths."""
import csv, hashlib, json, re
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path
import json5
from urllib.parse import parse_qs, urlparse
import pyarrow as pa
import pyarrow.parquet as pq
import shapely
from shapely.geometry import Point, shape
from pyproj import Transformer

ROOT = Path(__file__).resolve().parents[1]
SOURCES = ROOT / 'sources_20261121'

def dump(path, value):
    path.write_text(json.dumps(value, indent=2, sort_keys=True) + '\n')

def save(out, name, rows, csv_copy=False):
    pq.write_table(pa.Table.from_pylist(rows), out / (name+'.parquet'), compression='zstd')
    if csv_copy and not rows:
        (out/(name+'.csv')).unlink(missing_ok=True)
    if rows and csv_copy:
        with (out/(name+'.csv')).open('w', newline='') as f:
            w=csv.DictWriter(f, fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)

def read_source(name):
    p=SOURCES/name
    provenance=json.loads((SOURCES/(name+'.provenance.json')).read_text())
    assert provenance.get('status')==200, name
    assert hashlib.sha256(p.read_bytes()).hexdigest()==provenance['sha256'], name
    value=json.loads(p.read_text())
    limit=parse_qs(urlparse(provenance['url']).query).get('$limit')
    if limit and isinstance(value,list):
        assert len(value)<int(limit[0]), f'Possibly truncated source: {name}'
    return value

# Transcribed after visual inspection of DCP Table 3-G, printed page 58.
# Entries are physical platforms, not platform edges. Plain feet use 0.3048.
PLATFORMS = [
 ('L01','island',545,None,None),('L02','island',610,None,None),
 ('L03','island',519,None,None),('L05','side',None,529,529),
 ('L06','side',None,534,534),('L08','island',530,None,None),
 ('L10','side',None,530,530),('L11','side',None,530,530),
 ('L12','side',None,519,519),('L13','side',None,530,530),
 ('L14','side',None,540,540),('L15','side',None,530,538),
 ('L16','side',None,540,540),('L17','island',540,None,None),
 ('L19','side',None,540,540),('L20','side',None,540,540),
 ('L21','side',None,540,540),('L22','island_and_side',546,None,540),
 ('L24','island',550,None,None),('L25','side',None,518,518),
 ('L26','side',None,523,523),('L27','side',None,531,534),
 ('L28','island',575,None,None),('L29','island',561,None,None)]

def check_partition(rows, direction, cid, l_ids):
    assert 0 < len(rows) < 100000, 'Empty or possibly truncated demand partition'
    keys=set()
    for r in rows:
        a,b=int(r['origin_station_complex_id']),int(r['destination_station_complex_id'])
        assert int(r['year'])==2026 and int(r['month'])==10
        assert (a==cid if direction=='origin' else b==cid and a not in l_ids)
        assert r['day_of_week'] in ['Monday','Tuesday','Wednesday','Thursday','Friday','Saturday','Sunday']
        assert 0<=int(r['hour_of_day'])<24 and float(r['estimated_average_ridership'])>=0
        key=(a,b,r['day_of_week'],int(r['hour_of_day']))
        assert key not in keys, 'Duplicate demand key'
        keys.add(key)

def build(out=ROOT/'data'):
    out.mkdir(parents=True,exist_ok=True)
    stations=read_source('stations.json')
    l=sorted((s for s in stations if s['line']=='Canarsie'),key=lambda s:s['gtfs_stop_id'])
    assert {s['gtfs_stop_id'] for s in l}=={r[0] for r in PLATFORMS}
    ids={int(s['complex_id']) for s in l}
    assert len(l)==len(ids)==24
    save(out,'official_station_records',stations)
    save(out,'l_station_complex_crosswalk',l,True)
    names={s['gtfs_stop_id']:s['stop_name'] for s in l}
    platform_rows=[]
    for sid,kind,island,north,south in PLATFORMS:
        for label,length in [('island',island),('Manhattan-bound side',north),('Canarsie-bound side',south)]:
            if length is None: continue
            platform_rows.append(dict(station_id=sid,station_name=names[sid],platform_type=kind,
                platform_label=label,length_ft=length,length_m=length*.3048,source_year=2008,
                source='NYC DCP Broadway Junction study, Table 3-G, printed page 58; source credited to NYCT',
                evidence_status='historical_official_not_currently_confirmed',approved_for_simulation=False))
    save(out,'l_platform_lengths_historical',platform_rows,True)

    envelopes=read_source('station_envelopes.geojson')['features']
    assert len(envelopes)<2000
    xy=Transformer.from_crs(4326,2263,always_xy=True)
    polygons=[(f,shapely.transform(shape(f['geometry']),xy.transform,interleaved=False)) for f in envelopes]
    matches=[]; selected={}
    for s in l:
        p=Point(*xy.transform(float(s['gtfs_longitude']),float(s['gtfs_latitude'])))
        candidates=sorted(((p.distance(g)*1200/3937,f,g) for f,g in polygons),key=lambda t:t[0])
        near=[x for x in candidates if x[0]<30] or candidates[:1]
        for dist,f,g in near:
            prop=f['properties']; selected[prop['shape_id']]=f
            matches.append(dict(station_id=s['gtfs_stop_id'],station_name=s['stop_name'],
                shape_id=prop['shape_id'],envelope_name=prop['station_name'],distance_m=dist,
                contains_station_centre=g.covers(p),status='station_outline_candidate_not_platform_geometry'))
    save(out,'l_station_envelope_candidates',matches,True)
    envelope_match_count=len(matches)
    dump(out/'l_station_envelopes.geojson',dict(type='FeatureCollection',features=list(selected.values())))

    # Secondary records are a comparison, not approved platform dimensions.
    js=(SOURCES/'subways_data.js').read_text()
    start=re.search(r'const RAW_B1\s*=\s*',js).end()
    secondary=json5.loads(js[start:js.index('const RAW_B2')].strip().rstrip(';'))['Q']
    geo_text=(SOURCES/'subways_geo.js').read_text()
    geo=json5.loads(geo_text[geo_text.index('={')+1:].strip().rstrip(';'))
    review=[]
    for r in secondary:
        sid=geo.get('B1:Q:'+r['name'],{}).get('gtfs')
        if sid not in names: continue
        old=[x['length_ft'] for x in platform_rows if x['station_id']==sid]
        new=[x.get('len_ft') for x in r.get('platforms',[]) if x.get('len_ft')]
        review.append(dict(station_id=sid,station_name=names[sid],
            historical_length_values_ft=sorted(set(old)),secondary_length_values_ft=sorted(set(new)),
            differing_length_values=sorted(set(old))!=sorted(set(new)),
            secondary_platform_records=len(r.get('platforms',[])),
            issue='Four platform records and track 3 in two-track L station; reject automatic import' if sid=='L16' else 'Platform versus edge definitions and dates require review',
            approved_for_simulation=False))
    assert len(review)==24, f'Secondary join found {len(review)} of 24'
    save(out,'l_platform_source_review',review,True)

    demand_counts=[]; totals=defaultdict(float)
    writer=None
    try:
        for cid in sorted(ids):
            for direction in ['origin','destination']:
                filename=f'od_oct2026_{direction}_{cid}.json'; rows=read_source(filename)
                check_partition(rows,direction,cid,ids)
                normalized=[]
                for r in rows:
                    row={k:int(r[k]) for k in ['year','month','hour_of_day','origin_station_complex_id','destination_station_complex_id']}
                    row['day_of_week']=r['day_of_week']; row['estimated_average_ridership']=float(r['estimated_average_ridership'])
                    normalized.append(row)
                    if direction=='origin': totals[(cid,row['day_of_week'],row['hour_of_day'])]+=row['estimated_average_ridership']
                t=pa.Table.from_pylist(normalized)
                if writer is None: writer=pq.ParquetWriter(out/'l_related_od_oct2026.parquet',t.schema,compression='zstd')
                writer.write_table(t)
                demand_counts.append(dict(file=filename,rows=len(rows)))
    finally:
        if writer: writer.close()
    entries=[]; entry_coverage=[]
    for cid in sorted(ids):
        rows=read_source(f'entries_oct2026_{cid}.json')
        assert 0<len(rows)<50000
        seen=set()
        for r in rows:
            assert int(r['station_complex_id'])==cid and r['transit_timestamp'].startswith('2026-10-')
            assert r['transit_timestamp'] not in seen
            seen.add(r['transit_timestamp'])
            entries.append(dict(station_complex_id=cid,local_timestamp=r['transit_timestamp'],
                entries=float(r['entries']),fare_transfers=float(r['fare_transfers'])))
        entry_coverage.append(dict(station_complex_id=cid,hours_present=len(seen),missing_hours=744-len(seen)))
    save(out,'l_complex_hourly_entries_oct2026',entries)
    save(out,'l_complex_entry_coverage',entry_coverage,True)
    save(out,'l_complex_average_origin_demand',[dict(station_complex_id=k[0],day_of_week=k[1],hour_of_day=k[2],estimated_entries=v) for k,v in sorted(totals.items())],True)

    # Preserve all nullable columns. Arrow inference from just the first row can drop fields.
    metadata=read_source('g8es-h7gb_metadata.json')
    fields=[c['fieldName'] for c in metadata['columns'] if not c['fieldName'].startswith(':')]
    schedule=[]; schedule_counts=[]
    files=sorted(p for p in SOURCES.glob('l_operating_*.json') if not p.name.endswith('.provenance.json'))
    assert len(files)==8
    for p in files:
        rows=read_source(p.name); assert 0<len(rows)<50000
        assert all(r['line']=='L' and r['service_date'][:10]==p.stem[-10:] for r in rows)
        schedule.extend({k:r.get(k) for k in fields} for r in rows)
        schedule_counts.append(dict(file=p.name,rows=len(rows)))
    save(out,'l_operating_schedule_aug2026',schedule)
    groups=defaultdict(list)
    identity=['service_date','train_id','schedule_file_number','supplement_schedule_number']
    for r in schedule: groups[tuple(r[k] or '' for k in identity)].append(r)
    trips=[]; duplicate_orders=0; track_direction=Counter()
    for key,rows in sorted(groups.items()):
        rows.sort(key=lambda r:int(r['stop_order']))
        duplicate_orders+=len(rows)-len({r['stop_order'] for r in rows})
        first,last=rows[0],rows[-1]
        for r in rows:
            if r['revenue_service']=='1': track_direction[(r['direction'],r['track'])]+=1
        trips.append(dict(zip(identity,key))|dict(trip_type=first['trip_type'],direction=first['direction'],
            origin=first['origin_gtfs_stop_id'],destination=first['destination_gtfs_stop_id'],
            first_time=first['departure_time'] or first['arrival_time'],last_time=last['arrival_time'] or last['departure_time'],
            next_trip_type=first['next_trip_type'],next_trip_time=first['next_trip_time'],
            row_count=len(rows),link_status='not_resolved_to_unique_next_trip'))
    index=defaultdict(list)
    for i,t in enumerate(trips):
        index[(t['first_time'],t['trip_type'],t['origin'])].append(i)
    link_rows=[]
    for i,t in enumerate(trips):
        matches=index.get((t['next_trip_time'],t['next_trip_type'],t['destination']),[]) if t['next_trip_time'] else []
        gap=None
        if t['next_trip_time'] and t['last_time']:
            gap=(datetime.fromisoformat(t['next_trip_time'])-datetime.fromisoformat(t['last_time'])).total_seconds()
        status='missing_next_time' if not t['next_trip_time'] else 'unmatched'
        if len(matches)>1: status='ambiguous'
        if len(matches)==1: status='unique_candidate'
        if t['next_trip_time'] and gap is None: status='missing_trip_end_time'
        if gap is not None and gap<0: status='negative_time_gap'
        t['link_status']=status
        link_rows.append(dict(from_trip_index=i,next_trip_index=matches[0] if len(matches)==1 else None,
            match_count=len(matches),terminal_gap_seconds=gap,status=status,
            approved_for_fleet=False))
    predecessors=Counter(r['next_trip_index'] for r in link_rows if r['status']=='unique_candidate')
    for r in link_rows:
        if r['status']=='unique_candidate' and predecessors[r['next_trip_index']]>1:
            r['status']='multiple_predecessors'; trips[r['from_trip_index']]['link_status']=r['status']
    save(out,'l_operating_trip_candidates',trips,True)
    save(out,'l_next_trip_link_candidates',link_rows,True)
    save(out,'l_scheduled_track_direction_counts',[dict(direction=k[0],track=k[1],passenger_stop_rows=v) for k,v in sorted(track_direction.items(),key=lambda x:str(x[0]))],True)
    summary=dict(platform_stations=24,historical_platform_records=len(platform_rows),
        secondary_length_disagreements=sum(r['differing_length_values'] for r in review),
        station_envelopes_downloaded=len(envelopes),l_envelope_candidates=envelope_match_count,
        od_rows=sum(r['rows'] for r in demand_counts),od_partitions=demand_counts,
        hourly_entry_rows=len(entries),entry_coverage=entry_coverage,
        operating_schedule_rows=len(schedule),operating_schedule_partitions=schedule_counts,
        operating_trip_candidates=len(trips),duplicate_stop_orders=duplicate_orders,
        operating_trip_types=dict(Counter(t['trip_type'] for t in trips)),
        trips_with_next_trip_time=sum(bool(t['next_trip_time']) for t in trips),
        next_trip_link_statuses=dict(Counter(r['status'] for r in link_rows)),
        latest_operating_service_date=max(r['service_date'] for r in schedule),
        simulation_ready=False,
        limitations=['October demand estimates are monthly averages, not individual observed journeys.',
            'L-complex-related demand does not cover all demand on the 18 connecting services.',
            'An L-complex origin or destination does not imply that the rider uses L.',
            'Route choice and platform walking times remain unmeasured in this package.',
            'Operating schedules are August evidence; do not attach their track/next-trip fields to November GTFS trips.',
            'Next-trip times are published planned links, not vehicle serial numbers or a validated finite fleet.',
            'Historical platform lengths and secondary conflicts do not establish current platform endpoints.'])
    dump(out/'supplement_validation.json',summary)
    provenance=[]
    for p in sorted(SOURCES.glob('*.provenance.json')):
        provenance.append(json.loads(p.read_text()))
    dump(out/'supplement_source_manifest.json',dict(sources=provenance))
    # Keep existing blockers but correct claims that these data have never been found.
    path=out/'validation.json'
    if path.exists():
        v=json.loads(path.read_text())
        v['supplement']='supplement_validation.json'
        v['warnings']=[x for x in v['warnings'] if 'Measured passenger demand' not in x]
        v['warnings'].append('Official October demand estimates and August operating schedules are now available; measured transfer walks and current platform endpoints remain unresolved.')
        for b in v['blocking_items']:
            if b['id']=='PLATFORMS': b['issue']='Historical official L platform lengths found for all 24 stations. Current endpoints, usable edges and conflicting secondary records still require review.'
            if b['id']=='FLEET': b['issue']='August operating schedules contain next-trip times and non-passenger movements. Their links and coverage are not yet validated as a finite fleet; November GTFS still has no block_id.'
        dump(path,v)
    path=out.parent/'configs/assumptions.json'
    if path.exists():
        a=json.loads(path.read_text())
        a['passengers']['status']='official_estimated_demand_available_not_yet_assigned_to_routes'
        a['passengers']['generation_rule']='Use October 2026 origin/destination averages by weekday and hour as the empirical demand input. Choose feasible itineraries in a separate declared model; station-complex totals are not L-only boardings. Do not force the previous 50/50 direct/transfer split. The old capacity-scaled demand remains an optional synthetic stress test only.'
        a['passengers']['capacity_rule']='Preserve the same arrival demand for every controller. Train capacity limits boarding, not the number of passengers generated.'
        a['passengers']['measurement_limit']='MTA estimates destinations from later fare entries; routes and transfer walks are not observed. This download covers pairs touching L complexes, not the full expanded system.'
        a['fleet']='Use August operating schedules to develop and test same-train trip linking. Resolve ambiguous links and date coverage before selecting a finite fleet; do not merge August assignments into November trips.'
        for p in a['parameters']:
            if p['scope']=='passenger_demand': p['source']='Optional synthetic stress test only; base demand now has official October estimates'
        dump(path,a)
    return summary

if __name__=='__main__':
    result=build()
    print(json.dumps({k:v for k,v in result.items() if not isinstance(v,list)},indent=2))
