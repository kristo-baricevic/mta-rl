"""Bounded official operating-schedule evidence for expanded input review.

These historical assignments are evidence, not permission to replace November
GTFS or to connect tracks automatically. No simulation inputs are overwritten.
"""
import argparse,datetime,hashlib,json,urllib.parse,urllib.request
from pathlib import Path


def fetch(output,day):
    datetime.date.fromisoformat(day)
    output.mkdir(parents=True,exist_ok=False)
    jobs={
        'track_usage':dict(select='line,direction,gtfs_stop_id,track,trip_type,count(*) as records',
            where=f"service_date='{day}T00:00:00'",group='line,direction,gtfs_stop_id,track,trip_type',
            order='line,direction,gtfs_stop_id,track,trip_type',limit=50000),
        'g_working_timetable':dict(where=f"service_date='{day}T00:00:00' AND line='G'",
            order='train_id,stop_order,schedule_file_number,supplement_schedule_number',limit=50000),
        'f_working_timetable':dict(where=f"service_date='{day}T00:00:00' AND line='F'",
            order='train_id,stop_order,schedule_file_number,supplement_schedule_number',limit=50000)}
    records=[]
    for name,params in jobs.items():
        url='https://data.ny.gov/resource/g8es-h7gb.json?'+urllib.parse.urlencode({'$'+k:v for k,v in params.items()})
        record=dict(name=name,url=url,service_date=day,retrieved_utc=datetime.datetime.now(datetime.timezone.utc).isoformat())
        try:
            request=urllib.request.Request(url,headers={'User-Agent':'MTA-RL-academic-data-audit/0.1'})
            with urllib.request.urlopen(request,timeout=90) as response:body=response.read(40_000_001)
            if len(body)>40_000_000:raise ValueError('Response exceeds size bound')
            rows=json.loads(body)
            if not isinstance(rows,list) or not rows or len(rows)>=params['limit']:raise ValueError('Empty or potentially truncated response')
            (output/(name+'.json')).write_bytes(body)
            record.update(status='downloaded',rows=len(rows),bytes=len(body),sha256=hashlib.sha256(body).hexdigest())
        except Exception as error:record.update(status='failed',error=str(error))
        records.append(record)
        (output/'manifest.json').write_text(json.dumps(records,indent=2))
        print(json.dumps(record),flush=True)
    return records


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--date',required=True)
    parser.add_argument('--output-dir',type=Path,required=True);args=parser.parse_args()
    records=fetch(args.output_dir,args.date)
    if any(r['status']!='downloaded' for r in records):raise SystemExit(1)
