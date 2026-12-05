"""Save fixed multi-transfer journeys for a complete generated demand day.

Route calculations are shared by destination; individual arrival times are not
rounded or grouped. Partial completed destination files can be resumed only
with identical inputs. Unreachable passengers remain explicit output rows.
"""
import argparse,hashlib,json,time,resource,gc
from dataclasses import asdict
from pathlib import Path
import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.dataset as ds
import pyarrow.parquet as pq
from passenger_routes import ScheduledRouter,RULE


def build(schedule,demand,output,study_days=None):
    output.mkdir(parents=True,exist_ok=True)
    settings=json.loads((schedule/'inputs.json').read_text())
    if not settings.get('approved_for_route_assignment'):raise ValueError('Unapproved or superseded schedule inputs')
    from expanded_schedule import require_study_window
    if study_days is None:study_days=settings.get('study_days')
    if study_days is not None:
        if study_days not in (7,28):raise ValueError('Declared studies are seven or 28 days')
        require_study_window(settings,start_s=settings['start_s'],service_end_s=settings['start_s']+study_days*86400)
    demand_manifest=json.loads((demand/'manifest.json').read_text())
    files=[demand/r['file'] for r in demand_manifest['hours']]
    for row,path in zip(demand_manifest['hours'],files):
        if hashlib.sha256(path.read_bytes()).hexdigest()!=row['sha256']:raise ValueError('Demand input changed')
    signature=dict(rule=RULE,study_days=study_days,files={str(p):hashlib.sha256(p.read_bytes()).hexdigest() for p in
        [schedule/'inputs.json',schedule/'trips.parquet',demand/'manifest.json',
         Path(__file__),Path(__file__).with_name('passenger_routes.py')]})
    signature_file=output/'inputs.json'
    if signature_file.exists():
        if json.loads(signature_file.read_text())!=signature:raise ValueError('Cannot resume different routing inputs')
    else:signature_file.write_text(json.dumps(signature,indent=2))
    table=ds.dataset(files,format='parquet').to_table()
    if table.num_rows!=demand_manifest['generated_passengers']:raise ValueError('Demand count changed')
    trips=pq.read_table(schedule/'trips.parquet').to_pylist()
    if study_days is not None:
        require_study_window(settings,trips,start_s=settings['start_s'],service_end_s=settings['start_s']+study_days*86400)
    router=ScheduledRouter(trips,settings['platform_complexes'],settings['walking_links'])
    destinations=sorted(pc.unique(table['destination']).to_pylist());records=[];started=time.monotonic()
    for index,destination in enumerate(destinations):
        target=output/f'destination-{destination}.parquet';record_file=target.with_suffix('.json')
        if record_file.exists():
            record=json.loads(record_file.read_text())
            if not target.exists() or hashlib.sha256(target.read_bytes()).hexdigest()!=record['sha256']:raise ValueError('Saved route output changed')
        else:
            begin=time.monotonic();profile=router.destination_profile(destination)
            rows=table.filter(pc.equal(table['destination'],destination)).to_pylist();assigned=[];unassigned=0
            for i,row in enumerate(rows):
                best=profile.search(row['origin'],row['arrival_s'])
                if i in (0,len(rows)//2):
                    if best!=router.search(row['origin'],row['arrival_s'],{destination}).get(destination):
                        raise AssertionError('Shared route calculation differs from individual search')
                if best is None:
                    unassigned+=row['count'];assigned.append(dict(**row,legs=[],walking_s=[],walking_estimate_s=[],
                        scheduled_arrival_s=None,unresolved_reason='No scheduled journey in supplied service window'))
                else:
                    key,legs,walks=best
                    assigned.append(dict(**row,legs=[asdict(l) for l in legs],walking_s=list(walks),walking_estimate_s=list(walks),
                        scheduled_arrival_s=key[0],unresolved_reason=None))
            leg=pa.struct([(k,pa.string()) for k in ('service','origin','destination','intended_trip')])
            schema=pa.schema([('id',pa.string()),('count',pa.int64()),('arrival_s',pa.float64()),('origin',pa.string()),
                ('destination',pa.string()),('legs',pa.list_(leg)),('walking_s',pa.list_(pa.float64())),
                ('walking_estimate_s',pa.list_(pa.float64())),('scheduled_arrival_s',pa.float64()),('unresolved_reason',pa.string())])
            temporary=target.with_suffix('.tmp');pq.write_table(pa.Table.from_pylist(assigned,schema=schema),temporary,compression='zstd');temporary.replace(target)
            record=dict(destination=destination,passengers=sum(r['count'] for r in rows),unassigned_passengers=unassigned,
                file=target.name,sha256=hashlib.sha256(target.read_bytes()).hexdigest(),seconds=time.monotonic()-begin,
                profile_records=sum(map(len,profile.paths.values())))
            record_file.write_text(json.dumps(record,indent=2));del profile,rows,assigned;gc.collect()
        records.append(record)
        report=dict(rule=RULE,processed_destinations=len(records),total_destinations=len(destinations),
            processed_passengers=sum(r['passengers'] for r in records),requested_passengers=demand_manifest['generated_passengers'],
            unassigned_passengers=sum(r['unassigned_passengers'] for r in records),destinations=records,
            complete=len(records)==len(destinations),elapsed_this_run_seconds=time.monotonic()-started,
            peak_rss_bytes=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)
        report['ready']=report['complete'] and report['unassigned_passengers']==0
        (output/'manifest.json').write_text(json.dumps(report,indent=2))
        print(json.dumps({k:report[k] for k in ('processed_destinations','total_destinations','processed_passengers','unassigned_passengers')}),flush=True)
    return report


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--schedule',type=Path,required=True);p.add_argument('--demand',type=Path,required=True)
    p.add_argument('--output-dir',type=Path,required=True);p.add_argument('--study-days',type=int,choices=[7,28])
    a=p.parse_args();build(a.schedule,a.demand,a.output_dir,a.study_days)
