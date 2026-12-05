"""Fixed earliest scheduled journeys with multiple transfers on the 19 services.

Scan scheduled connections in time order. Retain arrival-time/path alternatives
so an earlier arrival with more changes cannot hide a later, simpler journey.
Live delays, actual loads and future disruption draws are never routing inputs.
"""
from bisect import bisect_left,bisect_right
from collections import defaultdict
from dataclasses import asdict,replace
from itertools import groupby
from pathlib import Path
import argparse,json,math,heapq
from journey_passengers import Journey,Leg
from data_core import SERVICES

RULE='scheduled_earliest_arrival_multitransfer_v2'


def path_key(legs,walks,pending=0):
    return (len(legs),tuple((l.service,l.intended_trip,l.origin,l.destination) for l in legs),walks,pending)


class ScheduledRouter:
    def __init__(self,trips,platform_complexes,walking_links):
        self.complexes=dict(platform_complexes);self.origins=defaultdict(list)
        self.connections=[];links=defaultdict(list);ids=set();seen_links=set()
        for p,c in sorted(self.complexes.items()):self.origins[c].append(p)
        for trip in sorted(trips,key=lambda t:t['id']):
            if not trip['id'] or trip['id'] in ids:raise ValueError('Unique trip IDs required')
            if trip['service'] not in SERVICES:raise ValueError('Passenger routes must stay within the approved 19 services')
            ids.add(trip['id']);previous=-1;platforms=set();stops=[]
            for stop in trip['stops']:
                p,a,d=stop['platform'],stop['arrival_s'],stop['departure_s']
                if p not in self.complexes or p in platforms:raise ValueError('Each trip needs unique mapped platforms')
                if not valid_time(a) or not valid_time(d) or not previous<=a<=d:raise ValueError('Invalid scheduled times')
                stops.append((p,a,d));platforms.add(p);previous=d
            if len(stops)<2:raise ValueError('Trip needs at least two stops')
            for i,(a,b) in enumerate(zip(stops,stops[1:])):
                self.connections.append((a[2],b[1],trip['id'],i,trip['service'],a[0],b[0]))
        self.connections.sort();self.departures=[c[0] for c in self.connections]
        for link in walking_links:
            a,b,w=link['from_platform'],link['to_platform'],link['walking_s']
            if a not in self.complexes or b not in self.complexes or not valid_time(w):raise ValueError('Invalid walking link')
            if (a,b) in seen_links:raise ValueError('Duplicate directed walking link')
            seen_links.add((a,b));links[a].append((b,w))
        # Walking may cross several explicitly supplied passages. Staying on
        # the same platform takes zero walking time; no cross-platform shortcut.
        self.walks={}
        for origin in self.complexes:
            distance={origin:0};pending=[(0,origin)]
            while pending:
                at,p=heapq.heappop(pending)
                if at!=distance[p]:continue
                for q,w in links[p]:
                    if at+w<distance.get(q,math.inf):
                        distance[q]=at+w;heapq.heappush(pending,(at+w,q))
            self.walks[origin]=sorted(distance.items())

    def search(self,origin,ready,destinations=None):
        if not valid_time(ready):raise ValueError('Invalid passenger arrival')
        frontier=defaultdict(list);on_train={};answers={}
        for p in self.origins.get(origin,()):frontier[p].append((ready,(),(),0))
        def put(platform,label):
            at,legs,walks,pending=label;key=path_key(legs,walks,pending)
            rows=frontier[platform]
            if any(r[0]<=at and path_key(*r[1:])<=key for r in rows):return
            rows[:]=[r for r in rows if not (at<=r[0] and key<=path_key(*r[1:]))]
            rows.append(label)
        start=bisect_left(self.departures,ready)
        for departure,bucket in groupby(self.connections[start:],key=lambda c:c[0]):
            if destinations and all(d in answers for d in destinations) and departure>max(answers[d][0][0] for d in destinations):break
            batch=list(bucket);changed=True
            # Equal-time connections can feed one another regardless of trip
            # ID order. Iterate to a fixed point; worse cyclic paths are rejected.
            while changed:
                changed=False
                for dep,arrival,tid,i,service,origin_platform,dest_platform in batch:
                    choices=[]
                    previous=on_train.get((tid,i))
                    if previous:
                        legs,walks=previous
                        choices.append(((*legs[:-1],replace(legs[-1],destination=dest_platform)),walks))
                    for at,legs,walks,pending in frontier.get(origin_platform,()):
                        if at>dep or (legs and legs[-1].intended_trip==tid):continue
                        choices.append(((*legs,Leg(service,origin_platform,dest_platform,tid)),
                            (*walks,pending) if legs else ()))
                    if not choices:continue
                    legs,walks=min(choices,key=lambda x:path_key(*x))
                    prior=on_train.get((tid,i+1))
                    if prior and path_key(*prior)<=path_key(legs,walks):continue
                    on_train[tid,i+1]=(legs,walks);changed=True
                    key=(arrival,*path_key(legs,walks));destination=self.complexes[dest_platform]
                    if destination not in answers or key<answers[destination][0]:answers[destination]=(key,legs,walks)
                    for platform,walking in self.walks[dest_platform]:
                        put(platform,(arrival+walking,legs,walks,walking))
        return answers

    def destination_profile(self,destination):return DestinationProfile(self,destination)


class DestinationProfile:
    """One backward scan answers every origin/time query for a destination.

Each platform retains only departures that improve the final arrival or the
declared tie-break. Passengers still keep their exact individual arrival times.
"""
    def __init__(self,router,destination):
        self.router=router;self.destination=destination;self.times=defaultdict(list);self.paths=defaultdict(list)
        on_train={}
        for departure,bucket in groupby(reversed(router.connections),key=lambda c:c[0]):
            batch=list(bucket);changed=True
            while changed:
                changed=False
                for dep,arrival,tid,i,service,origin,stop in batch:
                    choices=[];leg=Leg(service,origin,stop,tid)
                    if router.complexes[stop]==destination:choices.append((arrival,(leg,),()))
                    continued=on_train.get((tid,i+1))
                    if continued:
                        end,legs,walks=continued
                        choices.append((end,(replace(legs[0],origin=origin),*legs[1:]),walks))
                    for platform,walking in router.walks[stop]:
                        suffix=self.at_platform(platform,arrival+walking)
                        if suffix is None:continue
                        key,legs,walks=suffix
                        if legs[0].intended_trip==tid:continue  # Staying aboard is handled above.
                        choices.append((key[0],(leg,*legs),(walking,*walks)))
                    if not choices:continue
                    best=min(choices,key=lambda x:(x[0],*path_key(x[1],x[2])))
                    end,legs,walks=best;key=(end,*path_key(legs,walks));prior=on_train.get((tid,i))
                    if prior and (prior[0],*path_key(prior[1],prior[2]))<=key:continue
                    on_train[tid,i]=best;changed=True
                    self.put(origin,dep,(key,legs,walks))

    def put(self,platform,departure,path):
        times=self.times[platform];paths=self.paths[platform]
        if times and times[-1]>-departure:raise AssertionError('Profile scan reversed')
        if paths and paths[-1][0]<=path[0]:return
        if times and times[-1]==-departure:paths[-1]=path
        else:times.append(-departure);paths.append(path)

    def at_platform(self,platform,ready):
        i=bisect_right(self.times[platform],-ready)-1
        return self.paths[platform][i] if i>=0 else None

    def search(self,origin,ready):
        if not valid_time(ready):raise ValueError('Invalid passenger arrival')
        choices=[p for platform in self.router.origins.get(origin,()) if (p:=self.at_platform(platform,ready)) is not None]
        return min(choices,key=lambda p:p[0]) if choices else None


def valid_time(value):return type(value) in (int,float) and math.isfinite(value) and value>=0


def assign_routes(trips,platform_complexes,walking_links,demand):
    router=ScheduledRouter(trips,platform_complexes,walking_links)
    journeys=[];choices=[];unresolved=[];ids=set();requested=0;queries=defaultdict(list)
    for group in demand:
        if not group['id'] or group['id'] in ids or type(group['count']) is not int or group['count']<=0 or not valid_time(group['arrival_s']):
            raise ValueError('Unique passenger IDs, positive counts and finite arrival times required')
        ids.add(group['id']);requested+=group['count'];queries[group['origin'],group['arrival_s']].append(group)
    for (origin,ready),groups in sorted(queries.items(),key=lambda item:(str(item[0][0]),item[0][1])):
        answers=router.search(origin,ready,{g['destination'] for g in groups})
        for group in groups:
            best=answers.get(group['destination'])
            if best is None:
                unresolved.append(dict(demand=dict(group),reason='No feasible scheduled journey within the 19 services'))
                continue
            key,legs,walks=best
            journeys.append(asdict(Journey(group['id'],group['count'],ready,legs,walks,walks)))
            choices.append(dict(id=group['id'],scheduled_arrival_s=key[0]))
    journeys.sort(key=lambda g:g['id']);choices.sort(key=lambda g:g['id']);unresolved.sort(key=lambda g:g['demand']['id'])
    return json.loads(json.dumps(dict(rule=RULE,status='synthetic_assumption',ready=not unresolved,
        requested_passengers=requested,assigned_passengers=sum(g['count'] for g in journeys),
        unassigned_passengers=sum(g['demand']['count'] for g in unresolved),
        journeys=journeys,choices=choices,unresolved=unresolved),allow_nan=False))


def prepare_config(sim,config,services):
    """Resolve declared demand once using the simulator's published timetable."""
    trips=[]
    for duties in sim.duties.values():
        for duty in duties:
            epoch=duty['service_epoch_utc_s']
            trips.append(dict(id=duty['instance_id'],service=services[duty['instance_id']],stops=[
                dict(platform=r['stop_id'],arrival_s=epoch+r['arrival_s'],departure_s=epoch+r.get('departure_s',r['arrival_s']))
                for r in sim.times[duty['source_trip_id']]]))
    result=assign_routes(trips,config['platform_complexes'],config['walking_links'],config['demand'])
    return dict(config,services=dict(services),journeys=result['journeys'],route_assignment=result)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--input',type=Path,required=True,help='JSON with trips, platform_complexes, walking_links and demand')
    parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args();result=assign_routes(**json.loads(args.input.read_text()))
    with args.output.open('x') as file:json.dump(result,file,indent=2)
    if not result['ready']:raise SystemExit(2)
