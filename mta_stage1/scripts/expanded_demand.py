"""Download complete October OD estimates, with bounded, verified partitions.

No passenger rounding, arrival sampling, route filtering, or demand rescaling.
Unmodeled endpoints remain visible. Raw compressed CSV and query hashes survive
rebuilds; per-hour counts AND decimal sums must match the source inventory.
"""
import argparse,csv,gzip,hashlib,io,json,time,urllib.parse,urllib.request
from collections import Counter,defaultdict
from concurrent.futures import ThreadPoolExecutor,as_completed
from datetime import datetime,timezone
from decimal import Decimal
from pathlib import Path
import pyarrow as pa
import pyarrow.parquet as pq

ROOT=Path(__file__).resolve().parents[1]
DAYS=('Monday','Tuesday','Wednesday','Thursday','Friday','Saturday','Sunday')
FIELDS='day_of_week,hour_of_day,origin_station_complex_id,destination_station_complex_id,estimated_average_ridership'


def normalize(rows,modeled,day,hour,expected_rows,expected_sum):
    if day not in DAYS or not 0<=hour<24:raise ValueError('Invalid day/hour')
    result=[];seen=set();total=Decimal(0)
    for r in rows:
        origin=int(r['origin_station_complex_id']);destination=int(r['destination_station_complex_id'])
        value=Decimal(r['estimated_average_ridership'])
        if r['day_of_week']!=day or int(r['hour_of_day'])!=hour:raise ValueError('Wrong partition')
        if (origin,destination) in seen:raise ValueError('Duplicate OD record')
        if not value.is_finite() or value<0:raise ValueError('Invalid demand')
        seen.add((origin,destination));total+=value
        coverage=('both_endpoints_modeled' if origin in modeled and destination in modeled else
            'outside_destination' if origin in modeled else 'outside_origin' if destination in modeled else 'outside_both')
        result.append(dict(day_of_week=day,hour_of_day=hour,origin_station_complex_id=origin,
            destination_station_complex_id=destination,estimated_average_ridership=float(value),coverage=coverage))
    if len(result)!=expected_rows or total!=Decimal(expected_sum):raise ValueError('Source count or sum mismatch')
    return result


def url(params,suffix='json'):
    return 'https://data.ny.gov/resource/28vm-gjqr.'+suffix+'?'+urllib.parse.urlencode({'$'+k:str(v) for k,v in params.items()})


def request(address):
    for attempt in range(3):
        try:
            req=urllib.request.Request(address,headers={'User-Agent':'MTA-RL-research/0.1'})
            with urllib.request.urlopen(req,timeout=60) as response:body=response.read(32_000_001)
            if len(body)>32_000_000:raise ValueError('Download exceeds partition bound')
            return body
        except (OSError,TimeoutError):
            if attempt==2:raise
            time.sleep(1+attempt)


def inventory():
    address=url(dict(select='day_of_week,hour_of_day,count(*) as rows,sum(estimated_average_ridership) as ridership',
        where='year=2026 AND month=10',group='day_of_week,hour_of_day',order='day_of_week,hour_of_day',limit=1000))
    body=request(address);rows=json.loads(body)
    if {(r['day_of_week'],int(r['hour_of_day'])) for r in rows}!={(d,h) for d in DAYS for h in range(24)}:
        raise ValueError('Incomplete month inventory')
    return address,body,rows


def build(output,workers=4):
    output.mkdir(parents=True,exist_ok=True);raw=output/'raw';raw.mkdir(exist_ok=True)
    derived=output/'hourly';derived.mkdir(exist_ok=True)
    address,body,parts=inventory();(output/'source_inventory.json').write_bytes(body)
    patterns=pq.read_table(ROOT/'data/service_patterns.parquet').to_pylist()
    stations=pq.read_table(ROOT/'data/official_station_records.parquet').to_pylist()
    required={s for p in patterns for s in p['station_ids']}
    crosswalk={r['gtfs_stop_id']:int(r['complex_id']) for r in stations}
    if required-set(crosswalk):raise ValueError('Missing station-complex mapping')
    modeled={crosswalk[s] for s in required}
    source_files=[ROOT/'data/service_patterns.parquet',ROOT/'data/official_station_records.parquet']
    records=[]
    def one(part):
        day=part['day_of_week'];hour=int(part['hour_of_day']);stem=f'{day}-{hour:02d}'
        limit=100000 if int(part['rows'])<100000 else 200000
        query=url(dict(select=FIELDS,where=f"year=2026 AND month=10 AND day_of_week='{day}' AND hour_of_day={hour}",
            order='origin_station_complex_id,destination_station_complex_id',limit=limit),suffix='csv')
        if int(part['rows'])>=limit:raise ValueError('Partition needs narrower query')
        path=raw/(stem+'.csv.gz')
        if path.exists():data=gzip.decompress(path.read_bytes())
        else:
            data=request(query)
            # Verify before accepting it into the reusable download cache.
            normalize(csv.DictReader(io.StringIO(data.decode())),modeled,day,hour,int(part['rows']),part['ridership'])
            tmp=path.with_suffix('.tmp');tmp.write_bytes(gzip.compress(data,mtime=0));tmp.replace(path)
        rows=normalize(csv.DictReader(io.StringIO(data.decode())),modeled,day,hour,int(part['rows']),part['ridership'])
        pq.write_table(pa.Table.from_pylist(rows),derived/(stem+'.parquet'),compression='zstd')
        counts=Counter(r['coverage'] for r in rows);sums=defaultdict(float)
        for r in rows:sums[r['coverage']]+=r['estimated_average_ridership']
        return dict(file=str(path.relative_to(output)),url=query,rows=len(rows),
            raw_sha256=hashlib.sha256(data).hexdigest(),compressed_sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
            coverage_counts=dict(counts),coverage_ridership=dict(sums),source_sum=part['ridership'])
    manifest=dict(dataset='28vm-gjqr',year=2026,month=10,inventory_url=address,
        started_utc=datetime.now(timezone.utc).isoformat(),source_inputs={str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in source_files},
        modeled_complexes=sorted(modeled),partitions=[],complete=False,ready_for_simulation=False)
    with ThreadPoolExecutor(max_workers=workers) as pool:
        for future in as_completed([pool.submit(one,p) for p in parts]):
            records.append(future.result());manifest['partitions']=sorted(records,key=lambda r:r['file'])
            (output/'manifest.json').write_text(json.dumps(manifest,indent=2))
            if len(records)%12==0:print(json.dumps(dict(partitions=len(records),of=len(parts))),flush=True)
    _,after,latest=inventory()
    (output/'source_inventory_after.json').write_bytes(after)
    if parts!=latest:raise ValueError('Source changed during download; rebuild required')
    totals=Counter();sums=defaultdict(float)
    for r in records:
        totals.update(r['coverage_counts'])
        for k,v in r['coverage_ridership'].items():sums[k]+=v
    manifest.update(complete=True,completed_utc=datetime.now(timezone.utc).isoformat(),rows=sum(totals.values()),
        coverage_counts=dict(totals),coverage_ridership=dict(sums),
        remaining='Assign routes and declared passenger-generation assumptions; retain unserved and boundary demand')
    (output/'manifest.json').write_text(json.dumps(manifest,indent=2));print(json.dumps({k:v for k,v in manifest.items() if k not in ('partitions','modeled_complexes','source_inputs')},indent=2),flush=True)
    return manifest


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--output-dir',type=Path,required=True)
    args=p.parse_args();build(args.output_dir)
