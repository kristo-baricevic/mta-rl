from fetch_supplement import fetch, ROOT
import json, urllib.parse, concurrent.futures

def query(dataset,**params):
    return f'https://data.ny.gov/resource/{dataset}.json?'+urllib.parse.urlencode({'$'+k:v for k,v in params.items()})

if __name__=='__main__':
    jobs={
      'stations.json':query('39hk-dx4f',limit=1000,order='station_id'),
      'station_envelopes.geojson':'https://data.ny.gov/resource/vkng-7ivg.geojson?%24limit=2000',
      'od_months.json':query('28vm-gjqr',select='year,month,count(*) as rows',group='year,month',order='year DESC,month DESC',limit=24),
      'subways_data.js':'https://map.subs.nyc/data.js',
      'broadway_junction_study.pdf':'https://www.nyc.gov/assets/planning/download/pdf/plans/transportation/broadway_junction_complete.pdf',
      'nyct_transfer_model_appendix_alt.pdf':'https://new.mta.info/document/23156',
    }
    for meta in ROOT.glob('*_metadata.json'):
        dataset=meta.name.split('_')[0]
        for a in json.loads(meta.read_text()).get('metadata',{}).get('attachments',[]):
            jobs[a['filename']]=f"https://data.ny.gov/api/views/{dataset}/files/{a['assetId']}?download=true"
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
        for r in pool.map(lambda item:fetch(*item),jobs.items()): print(json.dumps(r),flush=True)
