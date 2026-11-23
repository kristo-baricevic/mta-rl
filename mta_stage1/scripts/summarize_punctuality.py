"""Report exact lateness separately from the established five-minute measure."""
from pathlib import Path
import json,statistics
import pyarrow.parquet as pq
ROOT=Path(__file__).resolve().parents[1]
def summarize(folder):
    rows=pq.read_table(folder/'trips.parquet').to_pylist()
    delays=sorted(r['arrival_delay_s'] for r in rows if r['completed'])
    departures=[max(0,r['departure_s']-r['requested_departure_s']) for r in rows if r['departure_s'] is not None]
    return dict(requested=len(rows),completed=len(delays),
        departures_within_one_minute=sum(d<=60 for d in departures),
        departures_within_five_minutes=sum(d<=300 for d in departures),
        mean_departure_delay_s=statistics.mean(departures) if departures else None,
        max_departure_delay_s=max(departures,default=None),
        no_positive_delay=sum(d<=1e-6 for d in delays),
        within_30_seconds=sum(d<=30 for d in delays),
        within_one_minute=sum(d<=60 for d in delays),
        within_five_minutes=sum(d<=300 for d in delays),
        mean_delay_s=statistics.mean(delays) if delays else None,
        median_delay_s=statistics.median(delays) if delays else None,
        p95_delay_s=delays[int(.95*(len(delays)-1))] if delays else None,
        max_delay_s=max(delays,default=None))
if __name__=='__main__':
    results={p:summarize(ROOT/'physical_results'/f'{p}_24h') for p in ['base_10mph','comparison_15mph']}
    out=ROOT/'dispatch_investigation';out.mkdir(exist_ok=True)
    (out/'punctuality.json').write_text(json.dumps(results,indent=2)+'\n')
    print(json.dumps(results,indent=2))
