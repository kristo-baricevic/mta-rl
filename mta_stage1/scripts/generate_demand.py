"""Approved hourly OD sampling; arrivals saved before any controller runs."""
import argparse,hashlib,json,math
from datetime import date,datetime,time,timedelta
from pathlib import Path
from zoneinfo import ZoneInfo
import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
from expanded_operating import load_profiles


def sample_hour(rows,day,hour,*,seed):
    if type(hour) is not int or not 0<=hour<24 or type(seed) is not int or seed<0:raise ValueError('Invalid sampling settings')
    day=date.fromisoformat(day);zone=ZoneInfo('America/New_York')
    midnight=datetime.combine(day,time(),zone)
    tomorrow=datetime.combine(day+timedelta(days=1),time(),zone)
    if tomorrow.timestamp()-midnight.timestamp()!=86400:raise ValueError('DST transition needs an explicit hourly demand policy')
    start=midnight.timestamp()+3600*hour;demand=[];inside=[];outside=[];seen=set()
    for row in sorted(rows,key=lambda r:(r['origin_station_complex_id'],r['destination_station_complex_id'])):
        origin=int(row['origin_station_complex_id']);destination=int(row['destination_station_complex_id'])
        rate=float(row['estimated_average_ridership']);pair=(origin,destination)
        if pair in seen or not math.isfinite(rate) or rate<0:raise ValueError('Duplicate or invalid OD estimate')
        seen.add(pair)
        if row['coverage'] not in {'both_endpoints_modeled','outside_origin','outside_destination','outside_both'}:
            raise ValueError('Unknown demand coverage')
        if row['coverage']!='both_endpoints_modeled':outside.append(rate);continue
        inside.append(rate)
        key=f'{seed}|{day.isoformat()}|{hour}|{origin}|{destination}'
        rng=np.random.Generator(np.random.PCG64(int.from_bytes(hashlib.sha256(key.encode()).digest()[:16],'big')))
        count=int(rng.poisson(rate))
        for i,arrival in enumerate(sorted(rng.uniform(start,start+3600,count))):
            demand.append(dict(id=f'{day.isoformat()}:{hour:02d}:{origin}:{destination}:{i}',count=1,
                arrival_s=float(arrival),origin=str(origin),destination=str(destination)))
    demand.sort(key=lambda r:(r['arrival_s'],r['id']))
    return dict(demand=demand,generated_passengers=len(demand),source_expected_in_scope=math.fsum(inside),
        source_expected_outside=math.fsum(outside),outside_source_pairs=len(outside),in_scope_source_pairs=len(inside))


def build(source,day,output):
    config=load_profiles();settings=config['passenger_generation'];seed=settings['seed']
    if settings['rule']!='poisson_od_counts_uniform_hourly_arrivals_v1':raise ValueError('Unsupported arrival rule')
    weekday=date.fromisoformat(day).strftime('%A');output.mkdir(parents=True,exist_ok=False)
    records=[]
    for hour in range(24):
        path=source/'hourly'/f'{weekday}-{hour:02d}.parquet'
        result=sample_hour(pq.read_table(path).to_pylist(),day,hour,seed=seed)
        demand=result.pop('demand');target=output/f'{hour:02d}.parquet'
        schema=pa.schema([('id',pa.string()),('count',pa.int64()),('arrival_s',pa.float64()),('origin',pa.string()),('destination',pa.string())])
        pq.write_table(pa.Table.from_pylist(demand,schema=schema),target,compression='zstd')
        result.update(hour=hour,source=str(path),source_sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
            file=target.name,sha256=hashlib.sha256(target.read_bytes()).hexdigest())
        records.append(result)
        print(json.dumps(dict(hour=hour,generated=result['generated_passengers'])),flush=True)
    report=dict(date=day,seed=seed,rule=settings['rule'],hours=records,
        generated_passengers=sum(r['generated_passengers'] for r in records),
        expected_passengers=math.fsum(r['source_expected_in_scope'] for r in records),
        outside_source_expected=math.fsum(r['source_expected_outside'] for r in records),
        ready_for_simulation=False,remaining='Assign all generated passengers fixed routes; retain unassigned people explicitly')
    (output/'manifest.json').write_text(json.dumps(report,indent=2));return report


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--source',type=Path,required=True);p.add_argument('--date',required=True)
    p.add_argument('--output-dir',type=Path,required=True);a=p.parse_args();build(a.source,a.date,a.output_dir)
