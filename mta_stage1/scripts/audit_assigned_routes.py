"""Check every saved itinerary against its timetable and approved walking links.

This is an input audit, not a train simulation. Unresolved experimental
passengers block the build. Approved nominal coverage exclusions are prepared
separately by select_study_demand.py, before controller comparisons.
"""
import argparse,hashlib,heapq,json,math
from collections import Counter,defaultdict
from pathlib import Path
import pyarrow.parquet as pq


class RouteAudit:
    def __init__(self,trips,complexes,links):
        self.complexes=complexes;self.trips={};self.links=defaultdict(list);self.walks={}
        for t in trips:
            if t['id'] in self.trips:raise ValueError('Duplicate timetable trip')
            self.trips[t['id']]=(t['service'],{s['platform']:(i,s['arrival_s'],s['departure_s']) for i,s in enumerate(t['stops'])})
        for link in links:self.links[link['from_platform']].append((link['to_platform'],link['walking_s']))

    def walking(self,origin,destination):
        if origin not in self.walks:
            distances={origin:0.};pending=[(0.,origin)]
            while pending:
                cost,p=heapq.heappop(pending)
                if cost!=distances[p]:continue
                for q,w in self.links[p]:
                    if cost+w<distances.get(q,math.inf):
                        distances[q]=cost+w;heapq.heappush(pending,(cost+w,q))
            self.walks[origin]=distances
        return self.walks[origin].get(destination,math.inf)

    def check(self,row):
        if type(row['count']) is not int or row['count']<=0 or not math.isfinite(row['arrival_s']):
            raise ValueError('Invalid passenger count/time')
        legs=row['legs'];walks=row['walking_s']
        if row['unresolved_reason'] is not None:
            if legs or walks or row['walking_estimate_s'] or row['scheduled_arrival_s'] is not None:
                raise ValueError('Unresolved passenger has an inconsistent itinerary')
            return False
        if not legs or len(walks)!=len(legs)-1 or row['walking_estimate_s']!=walks:
            raise ValueError('Invalid saved walking times')
        if self.complexes.get(legs[0]['origin'])!=row['origin'] or self.complexes.get(legs[-1]['destination'])!=row['destination']:
            raise ValueError('Journey endpoints differ from passenger demand')
        ready=row['arrival_s'];previous=None
        for i,leg in enumerate(legs):
            service,stops=self.trips[leg['intended_trip']]
            if service!=leg['service']:raise ValueError('Wrong intended service')
            if previous is not None:
                walking=self.walking(previous,leg['origin'])
                if not math.isfinite(walking) or walks[i-1]!=walking:raise ValueError('Journey violates declared walking time')
                ready+=walking
            a,b=stops[leg['origin']],stops[leg['destination']]
            if a[0]>=b[0] or ready>a[2]:raise ValueError('Scheduled connection cannot be reached')
            ready=b[1];previous=leg['destination']
        if ready!=row['scheduled_arrival_s']:raise ValueError('Saved destination arrival differs from timetable')
        return True


def build(schedule,assigned,output):
    settings=json.loads((schedule/'inputs.json').read_text())
    manifest=json.loads((assigned/'manifest.json').read_text())
    if not settings.get('approved_for_route_assignment'):raise ValueError('Unapproved schedule')
    if not manifest['complete']:raise ValueError('Finish the route build before the final audit')
    audit=RouteAudit(pq.read_table(schedule/'trips.parquet').to_pylist(),settings['platform_complexes'],settings['walking_links'])
    counts=Counter();origins=Counter();destinations=Counter();changes=Counter();seen=set();passenger_ids=set()
    for part in manifest['destinations']:
        if part['destination'] in seen:raise ValueError('Duplicate destination partition')
        seen.add(part['destination']);path=assigned/part['file']
        if hashlib.sha256(path.read_bytes()).hexdigest()!=part['sha256']:raise ValueError('Route partition changed')
        local=Counter()
        for batch in pq.ParquetFile(path).iter_batches(batch_size=8192):
            for row in batch.to_pylist():
                if not row['id'] or row['id'] in passenger_ids:raise ValueError('Missing or duplicate passenger ID')
                passenger_ids.add(row['id'])
                if row['destination']!=part['destination']:raise ValueError('Wrong destination partition')
                valid=audit.check(row);n=row['count'];kind='assigned' if valid else 'unresolved'
                counts[kind]+=n;local[kind]+=n
                if valid:changes[len(row['legs'])-1]+=n
                else:origins[row['origin']]+=n;destinations[row['destination']]+=n
        if sum(local.values())!=part['passengers'] or local['unresolved']!=part['unassigned_passengers']:
            raise ValueError('Partition passenger totals differ')
    if sum(counts.values())!=manifest['requested_passengers'] or counts['unresolved']!=manifest['unassigned_passengers']:
        raise ValueError('Whole-day passenger totals differ')
    report=dict(build_complete=True,requested_passengers=sum(counts.values()),assigned_passengers=counts['assigned'],
        unresolved_passengers=counts['unresolved'],ready=counts['unresolved']==0,
        blocking_rule='Any unresolved journey within this supplied population blocks the input set',
        transfers_per_assigned_passenger=dict(sorted(changes.items())),
        unresolved_by_origin=dict(origins.most_common()),unresolved_by_destination=dict(destinations.most_common()),
        validation='Every saved journey checked against intended trips, endpoints, connection timing, walking links, and final arrival',
        source_sha256={str(p):hashlib.sha256(p.read_bytes()).hexdigest() for p in
            (schedule/'inputs.json',schedule/'trips.parquet',assigned/'manifest.json',Path(__file__))})
    output.write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps({k:v for k,v in report.items() if k not in ('source_sha256','unresolved_by_origin','unresolved_by_destination')},indent=2))
    return report


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--schedule',required=True,type=Path)
    p.add_argument('--assigned',required=True,type=Path);p.add_argument('--output',required=True,type=Path)
    a=p.parse_args();report=build(a.schedule,a.assigned,a.output)
    if not report['ready']:raise SystemExit(2)
