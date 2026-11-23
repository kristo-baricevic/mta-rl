"""Optimistic nominal Canarsie berth demand, before any track conflicts."""
from pathlib import Path
from collections import defaultdict
import json
import pyarrow.parquet as pq
ROOT=Path(__file__).resolve().parents[1]

def overload(intervals,start,end):
    events=[]
    for vehicle,rows in intervals.items():
        merged=[]
        for a,b in sorted(rows):
            if b<=a:continue
            if merged and a<=merged[-1][1]:merged[-1][1]=max(b,merged[-1][1])
            else:merged.append([a,b])
        for a,b in merged:
            a=max(a,start);b=min(b,end)
            if a<b:events.extend([(a,1),(b,-1)])
    events.sort()
    count=0;previous=start;seconds=0;peak=0
    for t,change in events:
        if count>2:seconds+=t-previous
        count+=change;peak=max(peak,count);previous=t
    return dict(peak_simultaneous_berths=peak,seconds_needing_more_than_two=seconds)

def main():
    fleet=json.loads((ROOT/'configs/l_fleet_plan.json').read_text())
    start=fleet['scoring_start_utc_s'];end=start+86400
    by=defaultdict(list)
    for d in pq.read_table(ROOT/'data/l_november_duties.parquet').to_pylist():
        by[d['vehicle_id']].append(d)
    minimal=defaultdict(list);policy=defaultdict(list);layovers=[]
    for v,ds in by.items():
        ds.sort(key=lambda d:d['departure_utc_s'])
        for i,d in enumerate(ds):
            # Optimistically omit all travel across a berth and all switch time.
            if d['destination']=='L29':
                for table in [minimal,policy]:table[v].append((d['arrival_utc_s'],d['arrival_utc_s']+120))
            if d['origin']=='L29':
                for table in [minimal,policy]:table[v].append((d['departure_utc_s']-120,d['departure_utc_s']))
            if i+1<len(ds):
                n=ds[i+1];gap=n['departure_utc_s']-d['arrival_utc_s']
                if d['destination']=='L29' and n['origin']=='L29' and 120<=gap<=1000:
                    policy[v].append((d['arrival_utc_s'],n['departure_utc_s']))
                    if start<=d['arrival_utc_s']<end:layovers.append(dict(vehicle=v,arrival_s=d['arrival_utc_s'],departure_s=n['departure_utc_s'],gap_s=gap))
    report=dict(note='Nominal planned times, not observed execution. Optimistic berth demand: omits shunt time, train clearance, and East 105 positioning. Tests the current 1000-second storage rule without changing assignments.',
                preparation_only=overload(minimal,start,end),
                with_short_layovers_in_platform=overload(policy,start,end),
                short_layovers=layovers)
    out=ROOT/'delay_investigation/nominal_terminal_capacity.json'
    out.write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps({k:v for k,v in report.items() if k!='short_layovers'},indent=2))
if __name__=='__main__':main()
