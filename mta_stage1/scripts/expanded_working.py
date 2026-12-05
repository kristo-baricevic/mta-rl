"""Preserve whole working timetables, including non-revenue fleet movements.

These dated observations support review; they are not November assignments.
The feed's line groups W under N and Z under J: use trip_line for service.
"""
import argparse,csv,gzip,hashlib,io,json,urllib.parse
from collections import Counter,defaultdict
from concurrent.futures import ThreadPoolExecutor,as_completed
from datetime import date,datetime,timezone
from pathlib import Path
import pyarrow as pa
import pyarrow.parquet as pq
from data_core import service_name,SERVICES
from expanded_demand import request
from review_l_operations import resolve_links,train_id_start

ROOT=Path(__file__).resolve().parents[1]


def summarize(rows,station_ids):
    groups=defaultdict(list);tracks=Counter();unlinked=[]
    for r in rows:
        key=tuple(r.get(k,'') for k in ('service_date','line','train_id','schedule_file_number','supplement_schedule_number','trip_type'))
        if r.get('train_id'):groups[key].append(r)
        else:unlinked.append(dict(r,unresolved_reason='Missing source train ID; cannot infer a trip or vehicle'))
        tracks[(r['service_date'],service_name(r.get('trip_line') or r['line']),r['gtfs_stop_id'],
            r.get('direction',''),r.get('track',''),r.get('trip_type',''),r.get('revenue_service',''))]+=1
    trips=[]
    for key,group in sorted(groups.items()):
        group.sort(key=lambda r:int(r['stop_order']));first=group[0];last=group[-1]
        if len({int(r['stop_order']) for r in group})!=len(group):raise ValueError('Duplicate trip stop order')
        for field in ('trip_type','origin_gtfs_stop_id','destination_gtfs_stop_id'):
            if len({r.get(field,'') for r in group})!=1:raise ValueError('Inconsistent trip '+field)
        trips.append(dict(id=hashlib.sha256(json.dumps(key).encode()).hexdigest()[:24],
            service_date=key[0],line=key[1],train_id=key[2],schedule_file_number=key[3],supplement_schedule_number=key[4],
            service=service_name(first.get('trip_line') or first['line']),trip_type=first['trip_type'],
            origin=first.get('origin_gtfs_stop_id',''),destination=first.get('destination_gtfs_stop_id',''),
            first_time=first.get('departure_time') or first.get('arrival_time') or None,
            last_time=last.get('arrival_time') or last.get('departure_time') or None,
            next_trip_type=first.get('next_trip_type') or None,next_trip_time=first.get('next_trip_time') or None,
            locations=[r['gtfs_stop_id'] for r in group],tracks=[r.get('track','') for r in group],
            passenger_stops=[r['gtfs_stop_id'] for r in group if r.get('revenue_service')=='1' and r['gtfs_stop_id'] in station_ids],
            fleet_approved=False))
    usage=[dict(service_date=k[0],service=k[1],station_id=k[2],direction=k[3],source_track=k[4],
        trip_type=k[5],revenue_service=k[6],source_records=n,
        location_kind='passenger_station' if k[2] in station_ids else 'nonstation_operating_point')
        for k,n in sorted(tracks.items())]
    return dict(trips=trips,track_usage=usage,unlinked_rows=unlinked)


def source_url(params,suffix='json'):
    return 'https://data.ny.gov/resource/g8es-h7gb.'+suffix+'?'+urllib.parse.urlencode({'$'+k:str(v) for k,v in params.items()})


def link_candidates(trips):
    """Retain bad dates explicitly; never repair them to manufacture a fleet."""
    trips=[dict(t) for t in trips];valid=[];indices=[];links=[]
    for i,t in enumerate(trips):
        start=t['first_time'] or train_id_start(t['train_id'],t['service_date'])
        end=t['last_time']
        if start and end and datetime.fromisoformat(start)>datetime.fromisoformat(end):
            t['review_first_time']=start;t['start_time_basis']='invalid_source_times'
            links.append(dict(from_trip_index=i,to_trip_index=None,raw_next_time=t['next_trip_time'],
                reviewed_next_time=None,added_days=None,gap_seconds=None,status='invalid_source_times',match_count=0,fleet_approved=False))
        else:valid.append(t);indices.append(i)
    reviewed,candidates=resolve_links(valid)
    for i,t in zip(indices,reviewed):trips[i]=t
    for r in candidates:
        r['from_trip_index']=indices[r['from_trip_index']]
        if r['to_trip_index'] is not None:r['to_trip_index']=indices[r['to_trip_index']]
        links.append(r)
    return trips,sorted(links,key=lambda r:r['from_trip_index'])


def build(output,days):
    for day in days:date.fromisoformat(day)
    output.mkdir(parents=True,exist_ok=True);raw=output/'raw';raw.mkdir(exist_ok=True)
    stations={r['gtfs_stop_id'] for r in pq.read_table(ROOT/'data/official_station_records.parquet').to_pylist()}
    jobs=[];inventories=[]
    for day in days:
        address=source_url(dict(select='line,count(*) as rows',where=f"service_date='{day}T00:00:00'",group='line',order='line',limit=100))
        body=request(address);inventory=json.loads(body)
        if not inventory:raise ValueError('Missing dated working timetable')
        (output/(day+'-inventory.json')).write_bytes(body);inventories.append(dict(url=address,sha256=hashlib.sha256(body).hexdigest()))
        jobs.extend((day,r['line'],int(r['rows'])) for r in inventory)
    records=[];trips=[];usage=[];unlinked=[]
    def one(job):
        day,line,count=job
        if count>=100000:raise ValueError('Working timetable partition too large')
        address=source_url(dict(where=f"service_date='{day}T00:00:00' AND line='{line}'",
            order='train_id,schedule_file_number,supplement_schedule_number,stop_order',limit=100000),suffix='csv')
        path=raw/f'{day}-{line}.csv.gz'
        if path.exists():body=gzip.decompress(path.read_bytes())
        else:body=request(address)
        rows=list(csv.DictReader(io.StringIO(body.decode())))
        if len(rows)!=count:raise ValueError('Working timetable count differs from inventory')
        if not path.exists():path.write_bytes(gzip.compress(body,mtime=0))
        result=summarize(rows,stations)
        record=dict(url=address,file=str(path.relative_to(output)),rows=count,
            sha256=hashlib.sha256(body).hexdigest(),service_date=day,line=line)
        return record,result
    with ThreadPoolExecutor(max_workers=3) as pool:
        for future in as_completed([pool.submit(one,j) for j in jobs]):
            record,result=future.result();records.append(record);trips.extend(result['trips']);usage.extend(result['track_usage']);unlinked.extend(result['unlinked_rows'])
            (output/'download_manifest.json').write_text(json.dumps(dict(started_or_updated_utc=datetime.now(timezone.utc).isoformat(),
                inventories=inventories,files=sorted(records,key=lambda r:r['file']),complete=False),indent=2))
            if len(records)%5==0:print(json.dumps(dict(downloads=len(records),of=len(jobs))),flush=True)
    trips.sort(key=lambda t:(t['service_date'],t['line'],t['id']))
    trips,links=link_candidates(trips)
    pq.write_table(pa.Table.from_pylist(trips),output/'trip_evidence.parquet',compression='zstd')
    pq.write_table(pa.Table.from_pylist(links),output/'next_trip_evidence.parquet',compression='zstd')
    pq.write_table(pa.Table.from_pylist(usage),output/'track_usage.parquet',compression='zstd')
    (output/'unlinked_source_rows.json').write_text(json.dumps(unlinked,indent=2))
    report=dict(complete=True,files=sorted(records,key=lambda r:r['file']),inventories=inventories,
        source_rows=sum(r['rows'] for r in records),trips=len(trips),unlinked_source_rows=len(unlinked),trip_types=dict(Counter(t['trip_type'] for t in trips)),
        services=dict(Counter(t['service'] for t in trips)),missing_controlled_services=sorted(set(SERVICES)-{t['service'] for t in trips}),
        background_services=sorted({t['service'] for t in trips}-set(SERVICES)),
        next_trip_links=dict(Counter(l['status'] for l in links)),
        note='Historical evidence including relays, layups, put-ins and background services. Not November fleet assignments or approved movements.',
        ready_for_simulation=False)
    (output/'download_manifest.json').write_text(json.dumps(report,indent=2))
    print(json.dumps({k:v for k,v in report.items() if k not in ('files','inventories')},indent=2),flush=True)
    return report


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--output-dir',type=Path,required=True);p.add_argument('--dates',nargs='+',required=True)
    args=p.parse_args();build(args.output_dir,args.dates)
