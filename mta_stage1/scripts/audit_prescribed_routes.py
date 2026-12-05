"""Independent continuity and requested-trip coverage checks for fixed paths."""
import argparse
import hashlib
import json
import math
from collections import Counter,defaultdict
from pathlib import Path

import pyarrow.parquet as pq
import shapely
from expanded_connectors import ContactGraph
from expanded_operating import load_profiles,CONFIG

ROOT=Path(__file__).resolve().parents[1]


def audit_path(record,graph,direction_rules=None):
    if not record['resolved']:raise ValueError('Unresolved prescribed path')
    chosen=record['chosen'];points=chosen['points'];legs=chosen['legs']
    if [p['platform_id'] for p in points]!=record['platform_ids'] or len(legs)!=len(points)-1:
        raise ValueError('Scheduled stop sequence differs from physical path')
    for p in points:
        length=max(graph.cuts[p['part_id']]);half=p['train_length_m']/2
        if not half-1e-5<=p['centre_m']<=length-half+1e-5:raise ValueError('Train does not fit at platform')
        if p['direction'] not in (-1,1):raise ValueError('Invalid direction')
    total=0.;contacts=0
    def same(a,b):return a[0]==b[0] and abs(a[1]-b[1])<2e-5
    def connected(a,b):
        if same(a,b):return True
        seed=(a[0],min(graph.cuts[a[0]],key=lambda x:abs(x-a[1])))
        if not same(seed,a):return False
        pending=[seed];seen={seed}
        while pending:
            node=pending.pop()
            for other,cost in graph.adj[node]:
                if cost!=0 or other in seen:continue
                if same(other,b):return True
                seen.add(other);pending.append(other)
        return False
    for start,end,leg in zip(points,points[1:],legs):
        segments=leg['segments']
        if not segments:raise ValueError('Empty interstation movement')
        cursor=(start['part_id'],start['centre_m']);heading=None;distance=0.
        for i,s in enumerate(segments):
            part=s['part_id'];a,b=s['from_m'],s['to_m'];length=max(graph.cuts[part])
            if direction_rules and part in direction_rules and (1 if b>a else -1) not in direction_rules[part]:
                raise ValueError('Path violates operating direction on '+part)
            if not all(math.isfinite(x) for x in (a,b,s['length_m'])) or not -1e-5<=min(a,b)<max(a,b)<=length+1e-5:
                raise ValueError('Invalid physical segment')
            if abs(s['length_m']-abs(b-a))>2e-5:raise ValueError('Incorrect segment distance')
            if not connected(cursor,(part,a)):raise ValueError(f"Disconnected path segments: {record['pattern_id']} {cursor} -> {(part,a)}")
            departure,arrival=graph.headings((part,a),(part,b))
            if heading and sum(x*y for x,y in zip(heading,departure))<=0:raise ValueError('Unplanned reversal')
            if i==0 and (part!=start['part_id'] or (b-a)*start['direction']<=0):raise ValueError('Wrong departure direction')
            contacts+=int(cursor[0]!=part);cursor=(part,b);heading=arrival;distance+=s['length_m']
        if not same(cursor,(end['part_id'],end['centre_m'])):raise ValueError('Wrong arrival location')
        if (segments[-1]['to_m']-segments[-1]['from_m'])*end['direction']<=0:raise ValueError('Wrong arrival direction')
        if abs(distance-leg['length_m'])>1e-4:raise ValueError('Incorrect leg distance')
        total+=distance
    if abs(total-chosen['length_m'])>1e-3:raise ValueError('Incorrect total distance')
    return dict(stops=len(points),legs=len(legs),track_changes=contacts)


def build(paths,schedule,output):
    parts_file=ROOT/'data/all_track_parts.parquet'
    graph=ContactGraph({r['part_id']:shapely.from_wkb(r['wkb_native']) for r in pq.read_table(parts_file).to_pylist()})
    records={p.stem:json.loads(p.read_text()) for p in sorted(paths.glob('p_*.json'))}
    cap=next(r['value'] for r in load_profiles()['operating'] if r['name']=='mainline_speed_cap')
    directions=defaultdict(set)
    for r in records.values():
        for p in r['chosen']['points']:directions[p['part_id']].add(p['direction'])
    checks={key:audit_path(r,graph,directions) for key,r in records.items()}
    trips=pq.read_table(schedule/'trips.parquet').to_pylist();by_service=Counter();optimistic_misses=Counter()
    for t in trips:
        if t['service']=='L':continue
        r=records[t['pattern_id']]
        if r['service']!=t['service'] or r['platform_ids']!=[s['platform'] for s in t['stops']]:
            raise ValueError('Dated trip does not match its prescribed path')
        by_service[t['service']]+=1
        for a,b,leg in zip(t['stops'],t['stops'][1:],r['chosen']['legs']):
            if leg['length_m']>cap*(b['arrival_s']-a['departure_s'])+1e-4:
                optimistic_misses[t['service']]+=1
    files=[parts_file,CONFIG,schedule/'trips.parquet',paths/'coverage.json',Path(__file__),*sorted(paths.glob('p_*.json'))]
    report=dict(status='passed_geometry_and_coverage',patterns=len(checks),requested_connecting_trips=sum(by_service.values()),
        trips_by_service=dict(by_service),checks=checks,
        dated_intervals_beyond_optimistic_speed_bound=dict(optimistic_misses),
        timetable_feasibility_verified=False,terminal_storage_and_fleet_verified=False,
        source_sha256={str(p):hashlib.sha256(p.read_bytes()).hexdigest() for p in files})
    output.write_text(json.dumps(report,indent=2))
    print(json.dumps({k:v for k,v in report.items() if k not in ('source_sha256','checks')},indent=2))
    return report


if __name__=='__main__':
    p=argparse.ArgumentParser()
    for name in ('paths','schedule','output'):p.add_argument('--'+name,type=Path,required=True)
    a=p.parse_args();build(a.paths,a.schedule,a.output)
