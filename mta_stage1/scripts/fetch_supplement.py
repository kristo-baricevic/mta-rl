"""Bounded public-source downloads with query URLs, timestamps and hashes."""
from pathlib import Path
import urllib.request, json, hashlib, datetime, concurrent.futures
ROOT=Path(__file__).resolve().parents[1]/'sources_20261121'
ROOT.mkdir(exist_ok=True)

def fetch(name,url):
    path=ROOT/name
    record={'file':name,'url':url,'retrieved_utc':datetime.datetime.now(datetime.timezone.utc).isoformat()}
    try:
        req=urllib.request.Request(url,headers={'User-Agent':'MTA-RL-academic-data-audit/0.1'})
        with urllib.request.urlopen(req,timeout=45) as response:
            body=response.read(40_000_001)
            if len(body)>40_000_000: raise ValueError('Response exceeds 40MB bound; narrow query')
            record.update(status=response.status,content_type=response.headers.get('Content-Type'),bytes=len(body),sha256=hashlib.sha256(body).hexdigest())
            path.write_bytes(body)
    except Exception as e: record['error']=str(e)
    (ROOT/(name+'.provenance.json')).write_text(json.dumps(record,indent=2)+'\n')
    return record

if __name__=='__main__':
    jobs={f'{i}_metadata.json':f'https://data.ny.gov/api/views/{i}.json' for i in ['28vm-gjqr','5wq4-mkjj','39hk-dx4f','vkng-7ivg']}
    jobs.update({'subways_page.html':'https://map.subs.nyc/',
       'nyct_transfer_model_appendix.pdf':'https://www.mta.info/document/23156',
       'nyct_rules_2016.pdf':'https://data.ntsb.gov/Docket/Document/docBLOB?FileExtension=.PDF&FileName=2016+NYCT+Rules+and+Regulations-Master.PDF&ID=40460859'})
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
        for r in pool.map(lambda item:fetch(*item),jobs.items()): print(json.dumps(r),flush=True)
