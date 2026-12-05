"""Dated passenger timetable and explicit walking links for the 19 services.

This is a routing input, not a physical fleet assignment. Earlier service dates
are included when their GTFS trips run into the requested window.
"""
import argparse,hashlib,json,math
from collections import defaultdict,Counter
from datetime import datetime,timedelta
from pathlib import Path
from zoneinfo import ZoneInfo
import pyarrow as pa
import pyarrow.parquet as pq
from data_core import active_services,service_epoch,trip_key,SERVICES

ROOT=Path(__file__).resolve().parents[1]


def require_study_window(settings,trips=(),*,start_s,service_end_s):
    """A bounded routing check is not a full seven-/28-day schedule."""
    if not all(math.isfinite(t) for t in (start_s,service_end_s)) or service_end_s<=start_s:
        raise ValueError('Invalid study window')
    if settings.get('start_s')!=start_s or settings.get('end_s')!=service_end_s:
        raise ValueError('Timetable does not match the declared study window')
    for trip in trips:
        if trip['stops'][0]['departure_s']>=service_end_s:
            raise ValueError('A new trip begins in the finish period')
        if trip['stops'][-1]['arrival_s']<start_s:
            raise ValueError('Trip does not overlap the study window')


def platform_walks(platforms,transfers,multiplier,zero_minimum_walk_s=None):
    if not math.isfinite(multiplier) or multiplier<=0:raise ValueError('Invalid walking multiplier')
    stations=defaultdict(list);links={}
    for p in sorted(platforms):stations[p[:-1]].append(p)
    for row in transfers:
        if str(row['transfer_type'])=='3':continue
        origins=stations[row['from_stop_id']];destinations=stations[row['to_stop_id']]
        if not origins or not destinations:continue
        try:seconds=float(row['min_transfer_time'])
        except (TypeError,ValueError):raise ValueError('Explicit walking time required') from None
        if not math.isfinite(seconds) or seconds<0:raise ValueError('Invalid walking time')
        for a in origins:
            for b in destinations:
                if a==b:continue
                base=seconds
                if base==0:
                    if zero_minimum_walk_s is None or not math.isfinite(zero_minimum_walk_s) or zero_minimum_walk_s<=0:
                        raise ValueError('Source zero needs a positive inter-platform walking assumption')
                    base=zero_minimum_walk_s
                link=dict(from_platform=a,to_platform=b,walking_s=base*multiplier,
                    walking_low_s=base,walking_high_s=base*2,source_minimum_s=seconds,
                    status='synthetic_assumption',source='GTFS transfer minimum; declared 1/1.5/2 sensitivity',
                    train_movement_allowed=False)
                if (a,b) in links and links[a,b]!=link:raise ValueError('Conflicting walking records')
                links[a,b]=link
    return [v for _,v in sorted(links.items())]


def load_schedule(start,end,zero_minimum_walk_s=None,walking_multiplier=1.5):
    if not math.isfinite(start) or not math.isfinite(end) or end<=start:raise ValueError('Invalid window')
    names=['trip_templates','stop_times','calendar','calendar_dates','official_station_records','all_selected_transfers']
    tables={n:pq.read_table(ROOT/'data'/f'{n}.parquet').to_pylist() for n in names}
    templates={t['trip_id']:t for t in tables['trip_templates'] if t['service'] in SERVICES}
    times=defaultdict(list)
    for r in tables['stop_times']:
        if r['trip_id'] in templates:times[r['trip_id']].append(r)
    for rows in times.values():rows.sort(key=lambda r:r['stop_sequence'])
    complex_by_station={}
    for row in tables['official_station_records']:
        station=str(row['gtfs_stop_id']);complex_id=str(row['complex_id'])
        if station in complex_by_station and complex_by_station[station]!=complex_id:raise ValueError('Conflicting station complexes')
        complex_by_station[station]=complex_id
    lookback=int(max(t['last_arrival_s'] for t in templates.values())//86400)+2
    day=datetime.fromtimestamp(start,ZoneInfo('America/New_York')).date()-timedelta(days=lookback)
    last=datetime.fromtimestamp(end,ZoneInfo('America/New_York')).date()+timedelta(days=1)
    trips=[];platforms=set()
    while day<=last:
        epoch=service_epoch(day);active=active_services(day,tables['calendar'],tables['calendar_dates'])
        for t in templates.values():
            if t['service_id'] not in active or epoch+t['first_departure_s']>=end or epoch+t['last_arrival_s']<start:continue
            rows=times[t['trip_id']];platforms.update(r['stop_id'] for r in rows)
            trips.append(dict(id=trip_key(day,t['trip_id']),source_trip_id=t['trip_id'],service=t['service'],
                service_date=day.isoformat(),pattern_id=t['pattern_id'],stops=[dict(platform=r['stop_id'],
                    arrival_s=epoch+r['arrival_s'],departure_s=epoch+r['departure_s']) for r in rows]))
        day+=timedelta(days=1)
    if not trips:raise ValueError('No dated service in this window')
    missing=sorted(p for p in platforms if p[:-1] not in complex_by_station)
    if missing:raise ValueError(f'Unmapped station complexes: {missing}')
    return dict(start_s=start,end_s=end,trips=sorted(trips,key=lambda t:(t['stops'][0]['departure_s'],t['id'])),
        platform_complexes={p:complex_by_station[p[:-1]] for p in sorted(platforms)},
        walking_links=platform_walks(platforms,tables['all_selected_transfers'],walking_multiplier,zero_minimum_walk_s),
        source_sha256={n:hashlib.sha256((ROOT/'data'/f'{n}.parquet').read_bytes()).hexdigest() for n in names})


def build(start,end,output,walking_case='base',study_days=None):
    from expanded_operating import load_profiles
    config=load_profiles();walking=config['walking_zero_minimum']
    multiplier={'low':1.,'base':1.5,'high':2.}[walking_case]
    result=load_schedule(start,end,zero_minimum_walk_s=walking['low_s'],walking_multiplier=multiplier)
    if study_days is not None:
        if study_days not in (7,28):raise ValueError('Declared studies are seven or 28 days')
        require_study_window(result,result['trips'],start_s=start,service_end_s=start+study_days*86400)
        result.update(study_days=study_days,finish_cutoff_s=end+7200,
            input_kind='declared_study_timetable',ready_for_simulation=False)
    else:result['input_kind']='bounded_routing_check'
    output.mkdir(parents=True,exist_ok=False)
    result['walking_zero_minimum']=walking
    result['walking_case']=walking_case
    result['approved_for_route_assignment']=True
    pq.write_table(pa.Table.from_pylist(result.pop('trips')),output/'trips.parquet',compression='zstd')
    trips=pq.read_table(output/'trips.parquet').to_pylist()
    result.update(trip_counts=dict(Counter(t['service'] for t in trips)),trip_count=len(trips),
        note='Routing schedule only; does not assign physical vehicles or authorize track movements')
    (output/'inputs.json').write_text(json.dumps(result,indent=2))
    print(json.dumps({k:result[k] for k in ('trip_count','trip_counts','note')},indent=2))


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--start',required=True)
    window=p.add_mutually_exclusive_group(required=True);window.add_argument('--end');window.add_argument('--study-days',type=int,choices=[7,28])
    p.add_argument('--output-dir',type=Path,required=True);p.add_argument('--walking-case',choices=['low','base','high'],default='base');a=p.parse_args()
    start=datetime.fromisoformat(a.start).timestamp()
    end=datetime.fromisoformat(a.end).timestamp() if a.end else start+a.study_days*86400
    build(start,end,a.output_dir,a.walking_case,a.study_days)
