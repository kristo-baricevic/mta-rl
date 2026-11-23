"""Download October 2026 demand touching L station complexes; cache raw responses."""
import json, concurrent.futures, urllib.parse
from fetch_supplement import fetch, ROOT
stations=json.loads((ROOT/'stations.json').read_text())
ids=sorted({int(s['complex_id']) for s in stations if s['line']=='Canarsie'})
inside=','.join(map(str,ids))
def url(dataset, params):
    return 'https://data.ny.gov/resource/'+dataset+'.json?'+urllib.parse.urlencode({chr(36)+k:v for k,v in params.items()})
jobs={}
for cid in ids:
    for direction in ['origin','destination']:
        where=f'year=2026 AND month=10 AND {direction}_station_complex_id={cid}'
        if direction=='destination': where+=f' AND origin_station_complex_id NOT IN ({inside})'
        jobs[f'od_oct2026_{direction}_{cid}.json']=url('28vm-gjqr',{'select':'year,month,day_of_week,hour_of_day,origin_station_complex_id,destination_station_complex_id,estimated_average_ridership','where':where,'limit':100000,'order':'day_of_week,hour_of_day,origin_station_complex_id,destination_station_complex_id'})
    jobs[f'entries_oct2026_{cid}.json']=url('5wq4-mkjj',{'select':'transit_timestamp,station_complex_id,sum(ridership) as entries,sum(transfers) as fare_transfers','where':f"station_complex_id='{cid}' AND transit_timestamp >= '2026-10-01T00:00:00' AND transit_timestamp < '2026-11-01T00:00:00' AND transit_mode='subway'",'group':'transit_timestamp,station_complex_id','order':'transit_timestamp','limit':100000})
def run(item):
    name,u=item
    if (ROOT/name).exists() and len(json.loads((ROOT/name).read_text())) < 50000: return {'file':name,'cached':True}
    return fetch(name,u)
if __name__=='__main__':
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
        for result in pool.map(run,jobs.items()): print(json.dumps(result),flush=True)
