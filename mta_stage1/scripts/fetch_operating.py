import json,datetime,concurrent.futures,urllib.parse
from fetch_supplement import fetch,ROOT
def url(ds,**params): return 'https://data.ny.gov/resource/'+ds+'.json?'+urllib.parse.urlencode({chr(36)+k:v for k,v in params.items()})
latest=datetime.date.fromisoformat(json.loads((ROOT/'schedule_latest_l.json').read_text())[0]['service_date'][:10])
jobs={}
for i in range(8):
    d=latest-datetime.timedelta(days=i)
    jobs[f'l_operating_{d}.json']=url('g8es-h7gb',where=f"line='L' AND service_date='{d}T00:00:00'",limit=50000,order='train_id,stop_order,schedule_file_number,supplement_schedule_number')
jobs['l_running_times.json']=url('sp9g-mzjh',where="line='L'",limit=50000)
if __name__=='__main__':
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
        for r in pool.map(lambda x:fetch(*x),jobs.items()): print(json.dumps(r),flush=True)
