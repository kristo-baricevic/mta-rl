"""Fixed, counted multi-transfer itineraries on actual physical trains.

The railway owns motion and stop times. This bridge owns passengers from their
original arrival through final alighting, including passengers who never board.
Walking draws are private; public estimates use separately declared base times.
"""
from dataclasses import dataclass,replace,asdict
from collections import Counter,defaultdict
from bisect import bisect_right
from pathlib import Path
import heapq,json,math


@dataclass(frozen=True)
class Leg:
    service:str
    origin:str
    destination:str
    intended_trip:str


@dataclass(frozen=True)
class Journey:
    id:str
    count:int
    arrival_s:float
    legs:tuple[Leg,...]
    walking_s:tuple=()
    walking_estimate_s:tuple=()


@dataclass
class Portion:
    id:str
    root:str
    count:int
    leg:int=0
    state:str='not_started'
    train:str|None=None
    ready_s:float=0.
    walk_started_s:float|None=None


class JourneyPassengers:
    def __init__(self,journeys,services,*,capacity,boarding_rate,alighting_rate,platform_rate_factors=None,
                 arrival_stream=None,compact_completed=False,record_timeline=True):
        capacities=capacity.values() if isinstance(capacity,dict) else [capacity]
        if not capacity or any(type(x) is not int or x<=0 for x in capacities):raise ValueError('Positive capacity required')
        for rates in (boarding_rate,alighting_rate):
            values=rates.values() if isinstance(rates,dict) else [rates]
            if not rates or any(type(x) not in (int,float) or not math.isfinite(x) or x<=0 for x in values):
                raise ValueError('Positive service rates required')
        self.groups={};self.portions={};self.services=dict(services);self.capacity=dict(capacity) if isinstance(capacity,dict) else capacity
        self.boarding_rate=dict(boarding_rate) if isinstance(boarding_rate,dict) else boarding_rate
        self.alighting_rate=dict(alighting_rate) if isinstance(alighting_rate,dict) else alighting_rate
        self.platform_rate_factors=dict(platform_rate_factors or {})
        for key,value in self.platform_rate_factors.items():
            if not isinstance(key,tuple) or len(key)!=2 or any(not isinstance(k,str) or not k for k in key):raise ValueError('Service/platform rate key required')
            if type(value) not in (int,float) or not math.isfinite(value) or not 0<value<=1:raise ValueError('Invalid open-car rate factor')
        self.now=0.;self.person_seconds=0.;self.successes=0;self.events=[];self.sequence=0
        self.vehicle_successes=Counter();self.vehicle_person_seconds=defaultdict(float)
        self.open={};self.departed=set();self.loads=Counter();self.timeline=[]
        self.active_open=set();self.open_by_stop=defaultdict(set)
        self.vehicle_loads=Counter();self.vehicle_alighting_until={};self.calls={}
        self.alighting_until={};self.boarding_until={};self.sim=None;self.trips={};self.split=0
        self.trip_stop_order={};self.trip_stop_dep={}
        self.scored_roots=None;self.scored_start_s=None;self.transfer_links={}
        self.state_counts=Counter();self.scored_counts=Counter()
        self.waiting_by_stop=defaultdict(set);self.walking_by_stop=defaultdict(set)
        self.inbound_by_stop=defaultdict(set);self.onboard_by_trip=defaultdict(set)
        self.onboard_by_trip_stop=defaultdict(set)
        self._active_alighting_vehicles=set()
        self.arrival_stream=arrival_stream
        self.compact_completed=bool(compact_completed)
        self.record_timeline=bool(record_timeline)
        self._remaining_root_counts=Counter()
        self._archived_completed_count=0
        self._archived_scored_completed_count=0
        self._stream_loaded_count=0
        self._stream_scored_loaded_count=0
        for g in journeys:
            self._register_journey(g,schedule_arrival=True)
        if self.arrival_stream is not None:
            total=int(self.arrival_stream.total_passengers)
            if total<0:raise ValueError('Invalid arrival stream passenger total')
            self.state_counts['not_started']+=total
            self.scored_counts['not_started']+=total

    def _register_journey(self,g,*,schedule_arrival=True,from_stream=False):
        if g.id in self.groups or type(g.count) is not int or g.count<=0:raise ValueError('Unique groups with positive integer counts required')
        if not g.legs or len(g.walking_s)!=len(g.legs)-1 or len(g.walking_estimate_s)!=len(g.walking_s):raise ValueError('A walking time is required for every transfer')
        if any(not math.isfinite(x) or x<0 for x in (g.arrival_s,*g.walking_s,*g.walking_estimate_s)):raise ValueError('Invalid passenger time')
        if self.sim is not None:
            if g.arrival_s>=getattr(self.sim,'end',getattr(self.sim,'cutoff',math.inf)):
                raise ValueError('New passengers cannot arrive in the finish period')
            for leg in g.legs:
                order=self.trip_stop_order.get(leg.intended_trip)
                if order is None or self.services.get(leg.intended_trip)!=leg.service:raise ValueError('Unknown intended service/trip')
                if leg.origin not in order or leg.destination not in order or order[leg.destination]<=order[leg.origin]:raise ValueError('Invalid passenger route')
        self.groups[g.id]=g
        p=Portion(g.id,g.id,g.count)
        self.portions[g.id]=p
        self._remaining_root_counts[g.id]=g.count
        if from_stream:
            # Already counted in not_started by stream total; do not double-count.
            self._stream_loaded_count+=g.count
            if self._is_scored_arrival(g.arrival_s):
                self._stream_scored_loaded_count+=g.count
        else:
            self._index(p,1)
        for a,b in zip(g.legs,g.legs[1:]):
            self.transfer_links.setdefault(a.destination,set()).add((b.service,b.origin))
            self.transfer_links.setdefault(b.origin,set()).add((a.service,a.destination))
        if schedule_arrival:
            self.schedule(g.arrival_s,1,'arrival',g.id)

    def _is_scored_arrival(self,arrival_s):
        return self.scored_start_s is None or arrival_s>=self.scored_start_s

    def _is_scored_portion(self,p):
        if self.scored_roots is not None:
            return p.root in self.scored_roots
        if self.scored_start_s is not None:
            return self.groups[p.root].arrival_s>=self.scored_start_s
        return True

    def _memberships(self,p):
        g=self.groups[p.root];leg=g.legs[p.leg];key=(leg.origin,leg.service)
        if p.state=='waiting':yield self.waiting_by_stop,key
        elif p.state=='walking':yield self.walking_by_stop,key
        if p.state=='onboard':
            yield self.onboard_by_trip,p.train
            yield self.onboard_by_trip_stop,(p.train,leg.destination)
        if p.state in ('boarding','onboard','alighting') and p.leg+1<len(g.legs):
            following=g.legs[p.leg+1]
            yield self.inbound_by_stop,(following.origin,following.service)

    def _index(self,p,sign):
        """Update counts and local lookups around a passenger state change."""
        self.state_counts[p.state]+=sign*p.count
        if self._is_scored_portion(p):self.scored_counts[p.state]+=sign*p.count
        for index,key in self._memberships(p):
            if sign>0:index[key].add(p.id)
            else:
                index[key].remove(p.id)
                if not index[key]:del index[key]
        if self.state_counts[p.state]<0 or self.scored_counts[p.state]<0:raise AssertionError('Negative passenger count')

    def audit_counts(self):
        """Independent whole-population check for tests/checkpoints, once per audit.

        Normal events check local counts as they change. This linear audit replaces
        the old nested scan over every group at every simulation step.
        """
        roots=Counter();states=Counter();scored=Counter()
        expected=[defaultdict(set) for _ in range(5)]
        indexes=[self.waiting_by_stop,self.walking_by_stop,self.inbound_by_stop,self.onboard_by_trip,self.onboard_by_trip_stop]
        for p in self.portions.values():
            roots[p.root]+=p.count;states[p.state]+=p.count
            if self._is_scored_portion(p):scored[p.state]+=p.count
            for index,key in self._memberships(p):
                i=next(i for i,current in enumerate(indexes) if current is index)
                expected[i][key].add(p.id)
        if self.compact_completed:
            states['completed']+=self._archived_completed_count
            scored['completed']+=self._archived_scored_completed_count
        if self.arrival_stream is not None:
            unloaded=int(self.arrival_stream.total_passengers)-self._stream_loaded_count
            states['not_started']+=unloaded
            if self.scored_start_s is not None:
                scored_total=int(self.arrival_stream.count_from(self.scored_start_s))
            else:
                scored_total=int(self.arrival_stream.total_passengers)
            scored['not_started']+=scored_total-self._stream_scored_loaded_count
        if not self.compact_completed and roots!=Counter({g.id:g.count for g in self.groups.values()}):raise AssertionError('Passenger conservation failed')
        if states!=self.state_counts or scored!=self.scored_counts:raise AssertionError('Passenger state counts differ')
        if any(a!=b for a,b in zip(indexes,expected)):raise AssertionError('Passenger index differs')
        loads=Counter();vehicles=Counter()
        for p in self.portions.values():
            if p.state in ('boarding','onboard','alighting'):
                loads[p.train]+=p.count;vehicles[self.duties[p.train]['vehicle_id']]+=p.count
        if loads!=self.loads or vehicles!=self.vehicle_loads:raise AssertionError('Passenger train loads differ')
        for trip in loads:self._check_load(trip)

    def _check_load(self,trip):
        if not 0<=self.loads[trip]<=self.capacity_for(self.duties[trip]['vehicle_id']):
            raise AssertionError('Passenger capacity exceeded')

    def schedule(self,time,phase,kind,*args):
        if not math.isfinite(time) or time<self.now-1e-7:raise ValueError('Passenger event in the past')
        self.sequence+=1;heapq.heappush(self.events,(time,phase,self.sequence,kind,args))

    def bind(self,sim):
        if self.sim is not None:raise RuntimeError('Fresh bridge required')
        self.sim=sim;self.now=sim.engine.now
        if self.events and self.events[0][0]<self.now:raise ValueError('Passenger arrival predates initial state')
        if self.arrival_stream is not None:
            first_t=self.arrival_stream.peek_time()
            if first_t is not None and first_t<self.now:raise ValueError('Passenger arrival predates initial state')
        if hasattr(sim,'passenger_schedule'):
            duties,trips,services=sim.passenger_schedule()
            self.duties=duties;self.trips=trips
            if not self.services:self.services=dict(services)
            vehicles=sorted({d['vehicle_id'] for d in self.duties.values()})
        else:
            self.duties={d['instance_id']:dict(d,vehicle_id=v) for v,rows in sim.duties.items() for d in rows}
            vehicles=sorted(sim.duties)
            for trip,d in self.duties.items():
                self.trips[trip]=sim.times[d['source_trip_id']]
        if isinstance(self.capacity,dict) and not set(vehicles)<=set(self.capacity):raise ValueError('Missing vehicle capacity')
        for vehicle in vehicles:
            self.boarding_rate_for(vehicle);self.alighting_rate_for(vehicle)
        for trip,d in self.duties.items():
            epoch=d.get('service_epoch_utc_s',0.)
            order={};deps={}
            for idx,row in enumerate(self.trips[trip]):
                sid=row['stop_id']
                order[sid]=idx
                dep=epoch+row.get('departure_s',row['arrival_s'])
                deps[sid]=dep
                key=(sid,self.services.get(trip))
                self.calls.setdefault(key,[]).append(dep)
            self.trip_stop_order[trip]=order
            self.trip_stop_dep[trip]=deps
        for calls in self.calls.values():calls.sort()
        for g in self.groups.values():
            if g.arrival_s>=getattr(sim,'end',getattr(sim,'cutoff',math.inf)):
                raise ValueError('New passengers cannot arrive in the finish period')
            for leg in g.legs:
                order=self.trip_stop_order.get(leg.intended_trip)
                if order is None or self.services.get(leg.intended_trip)!=leg.service:raise ValueError('Unknown intended service/trip')
                if leg.origin not in order or leg.destination not in order or order[leg.destination]<=order[leg.origin]:raise ValueError('Invalid passenger route')
        sim.passenger_bridge=self

    def stop(self,trip,stop,time,departure):
        self.schedule(time,1,'open',trip,stop,departure)

    def arrive(self,trip,stop,time):self.schedule(time,1,'alight',trip,stop)

    def _notify(self,stop=None,service=None,trip=None):
        if not self.state_counts['waiting']:return
        if trip is not None:
            s=self.open.get(trip)
            if s and not s['closed'] and not s['requested'] and not s['busy'] and self.waiting_by_stop.get((s['stop'],self.services.get(trip))):
                self.schedule(self.now,5,'board',trip)
            return
        if stop is not None and service is not None:
            if not self.waiting_by_stop.get((stop,service)):return
            for t in sorted(self.open_by_stop.get((stop,service),())):
                s=self.open[t]
                if not s['closed'] and not s['requested'] and not s['busy']:self.schedule(self.now,5,'board',t)
            return
        for t in sorted(self.active_open):
            s=self.open[t]
            if not s['closed'] and not s['requested'] and not s['busy']:self.schedule(self.now,5,'board',t)

    def _board(self,trip):
        s=self.open[trip]
        if s['requested'] or s['closed'] or s['busy'] or self.alighting_until.get(trip,0)>self.now:return
        space=self.capacity_for(self.duties[trip]['vehicle_id'])-self.loads[trip]
        if space<=0:return
        svc=self.services.get(trip)
        stop_order=self.trip_stop_order[trip]
        cur_idx=stop_order[s['stop']]
        cur_dep=self.trip_stop_dep[trip][s['stop']]
        eligible=[]
        for pid in self.waiting_by_stop.get((s['stop'],svc),()):
            p=self.portions[pid]
            g=self.groups[p.root];leg=g.legs[p.leg]
            if p.state!='waiting' or leg.service!=svc or leg.origin!=s['stop']:continue
            dest_idx=stop_order.get(leg.destination)
            if dest_idx is None or dest_idx<=cur_idx:continue
            if trip!=leg.intended_trip and (leg.intended_trip,leg.origin) not in self.departed:continue
            if trip!=leg.intended_trip:
                if cur_dep<self.trip_stop_dep[leg.intended_trip][leg.origin]:continue
            eligible.append(p)
        if not eligible:return
        p=min(eligible,key=lambda p:(p.ready_s,p.root,p.id));count=min(p.count,space)
        self._index(p,-1)
        if count<p.count:
            original=p.count;p.count-=count;self._index(p,1);self.split+=1
            if p.count+count!=original:raise AssertionError('Passenger split lost people')
            p=replace(p,id=f'{p.root}/{self.split}',count=count);self.portions[p.id]=p
        p.state='boarding';p.train=trip;s['busy']=p.id;self.loads[trip]+=p.count
        self._index(p,1)
        self.vehicle_loads[self.duties[trip]['vehicle_id']]+=p.count
        self._check_load(trip)
        done_at=self.now+p.count/self.rate_at_stop('boarding',trip,s['stop'])
        self.boarding_until[trip]=done_at
        self.schedule(done_at,4,'board_done',trip,p.id)

    def request(self,trip,time):
        # Called after the pre-decision phases and before new boarding.
        self.advance(time,before_decision=True)
        s=self.open.get(trip)
        if s is None or s['closed'] or s['requested']:return
        if time<s['earliest']:return
        s['requested']=True;self.departed.add((trip,s['stop']))
        if self.record_timeline:
            self.timeline.append(dict(time_s=time,event='departure_request',trip=trip,stop=s['stop']))

    def depart(self,trip,time):
        self.advance(time)
        s=self.open.get(trip)
        if s is None:return
        if s['closed']:return
        if not s['requested'] or s['busy'] or time<self.alighting_until.get(trip,0):raise RuntimeError('Departure before passenger service completed')
        s['closed']=True
        self.active_open.discard(trip)
        key=(s['stop'],self.services.get(trip))
        bucket=self.open_by_stop.get(key)
        if bucket is not None:
            bucket.discard(trip)
            if not bucket:del self.open_by_stop[key]
        if self.record_timeline:
            self.timeline.append(dict(time_s=time,event='departure',trip=trip,stop=s['stop']))

    def _handle(self,kind,args):
        if kind=='arrival':
            p=self.portions[args[0]];self._index(p,-1);p.state='waiting';p.ready_s=self.now;self._index(p,1)
            leg=self.groups[p.root].legs[p.leg];self._notify(stop=leg.origin,service=leg.service)
        elif kind=='open':
            trip,stop,earliest=args
            old=self.open.get(trip)
            if old and not old['closed']:raise RuntimeError('Train opened a new stop before departure')
            self.open[trip]=dict(stop=stop,earliest=earliest,requested=False,closed=False,busy=None)
            self.active_open.add(trip)
            self.open_by_stop[(stop,self.services.get(trip))].add(trip)
            self._notify(trip=trip)
        elif kind=='board':self._board(args[0])
        elif kind=='board_done':
            trip,pid=args;p=self.portions[pid];s=self.open[trip]
            if s['busy']!=pid:raise RuntimeError('Invalid boarding completion')
            self._index(p,-1);p.state='onboard';s['busy']=None;self.boarding_until.pop(trip,None);self._index(p,1)
            if p.leg>0 and self.groups[p.root].legs[p.leg].intended_trip==trip and self._is_scored_portion(p):
                self.successes+=p.count
                self.vehicle_successes[self.duties[trip]['vehicle_id']]+=p.count
            self._notify(trip=trip)
        elif kind=='alight':
            trip,stop=args;end=self.now
            for pid in sorted(self.onboard_by_trip_stop.get((trip,stop),())):
                p=self.portions[pid]
                if p.train!=trip or p.state!='onboard' or self.groups[p.root].legs[p.leg].destination!=stop:continue
                self._index(p,-1);p.state='alighting';self._index(p,1);end+=p.count/self.rate_at_stop('alighting',trip,stop)
                self.schedule(end,1,'alight_done',p.id)
            self.alighting_until[trip]=end
            vid=self.duties[trip]['vehicle_id']
            self.vehicle_alighting_until[vid]=end
            if end>self.now:self._active_alighting_vehicles.add(vid)
        elif kind=='alight_done':
            p=self.portions[args[0]];trip=p.train;self._index(p,-1);g=self.groups[p.root];self.loads[trip]-=p.count
            self.vehicle_loads[self.duties[trip]['vehicle_id']]-=p.count;self._check_load(trip);p.train=None
            if p.leg+1==len(g.legs):
                p.state='completed'
                self._index(p,1)
                if self.compact_completed:
                    self._archived_completed_count+=p.count
                    if self._is_scored_portion(p):self._archived_scored_completed_count+=p.count
                    del self.portions[p.id]
                    self._remaining_root_counts[p.root]-=p.count
                    if self._remaining_root_counts[p.root]<=0:
                        del self._remaining_root_counts[p.root]
                        self.groups.pop(p.root,None)
            else:
                p.state='walking';p.walk_started_s=self.now
                duration=g.walking_s[p.leg];p.leg+=1
                self.schedule(self.now+duration,2,'walk_done',p.id)
                self._index(p,1)
            self._notify(trip=trip)
        elif kind=='walk_done':
            p=self.portions[args[0]];self._index(p,-1);p.state='waiting';p.ready_s=self.now;self._index(p,1)
            leg=self.groups[p.root].legs[p.leg];self._notify(stop=leg.origin,service=leg.service)
        else:raise ValueError('Unknown journey event')

    def _pump_stream(self,until):
        stream=self.arrival_stream
        if stream is None:return
        while True:
            t=stream.peek_time()
            if t is None or t>until:break
            g=stream.pop_next()
            self._register_journey(g,schedule_arrival=True,from_stream=True)

    def _advance(self,time):
        if time<self.now-1e-7:raise ValueError('Passenger clock reversed')
        dt=time-self.now
        if dt>0:
            count=sum(n for state,n in self.scored_counts.items() if state not in ('not_started','completed'))
            self.person_seconds+=count*dt
            vps=self.vehicle_person_seconds
            for v,n in self.vehicle_loads.items():
                if n:vps[v]+=n*dt
        self.now=time

    def advance(self,time,before_decision=False):
        while True:
            if self.arrival_stream is not None:
                stream_t=self.arrival_stream.peek_time()
                heap_t=self.events[0][0] if self.events else math.inf
                if stream_t is not None and stream_t<=time and stream_t<=heap_t:
                    self._pump_stream(min(time,heap_t))
            if not self.events:break
            at,phase=self.events[0][0],self.events[0][1]
            if at>time or (at==time and before_decision and phase>=3):break
            at,phase,seq,kind,args=heapq.heappop(self.events);self._advance(at);self._handle(kind,args)
        self._advance(time)
        if self.sim and (self._active_alighting_vehicles or self.boarding_until):
            pending=self.sim.engine.pending
            if pending:
                expired=[]
                for v in self._active_alighting_vehicles:
                    al=self.vehicle_alighting_until.get(v,0.)
                    if al<=time:
                        expired.append(v);continue
                    row=pending.get(v)
                    if row is not None:
                        task=row[0]
                        if al>task.earliest:
                            task.earliest=al;self.sim.engine.event(al,2,'wake',v,None)
                for v in expired:
                    self._active_alighting_vehicles.discard(v)
                for trip,bt in self.boarding_until.items():
                    if bt<=time:continue
                    s=self.open.get(trip)
                    if not (s and s['busy']):continue
                    v=self.duties[trip]['vehicle_id']
                    row=pending.get(v)
                    if row is None:continue
                    task=row[0]
                    if task.label.startswith('service:') and task.label[8:].rsplit(':',1)[0]==trip and bt>task.earliest:
                        task.earliest=bt;self.sim.engine.event(bt,2,'wake',v,None)

    def prepare(self,actions):
        now=self.sim.engine.now
        self.advance(now,before_decision=True)
        for trip,action in actions.items():
            if action>0:self.request(trip,now)
        self.advance(now)

    def allows_departure(self,trip):
        s=self.open.get(trip)
        return s is None or s['closed'] or s['requested']

    def dispatched(self,before):
        for v,label in before.items():
            if v not in self.sim.engine.pending and label.startswith('service:'):
                self.depart(label[8:].rsplit(':',1)[0],self.sim.engine.now)

    def next_time(self,cutoff):
        nxt=min(cutoff,self.events[0][0]) if self.events else cutoff
        if self.arrival_stream is not None:
            st=self.arrival_stream.peek_time()
            if st is not None:nxt=min(nxt,st)
        return nxt

    def onboard(self,vehicle):
        return self.vehicle_loads[vehicle]

    def capacity_for(self,vehicle):
        if isinstance(self.capacity,dict):
            if vehicle not in self.capacity:raise ValueError(f'Missing vehicle capacity: {vehicle}')
            return self.capacity[vehicle]
        return self.capacity

    def boarding_rate_for(self,vehicle):
        return self._rate_for(self.boarding_rate,vehicle,'boarding')

    def alighting_rate_for(self,vehicle):
        return self._rate_for(self.alighting_rate,vehicle,'alighting')

    def rate_at_stop(self,kind,trip,platform):
        vehicle=self.duties[trip]['vehicle_id']
        base=self.boarding_rate_for(vehicle) if kind=='boarding' else self.alighting_rate_for(vehicle)
        return base*getattr(self,'platform_rate_factors',{}).get((self.services[trip],platform),1.)

    @staticmethod
    def _rate_for(rates,vehicle,kind):
        if isinstance(rates,dict):
            if vehicle not in rates:raise ValueError(f'Missing vehicle {kind} rate: {vehicle}')
            return rates[vehicle]
        return rates

    def next_departure(self,platform,service,time):
        calls=self.calls.get((platform,service),())
        index=bisect_right(calls,time)
        return calls[index]-time if index<len(calls) else 0.

    def public_transfers(self,platform,service,arrival_estimates=None):
        waiting=walking=inbound=0;estimates=[]
        key=(platform,service)
        candidates=set().union(self.waiting_by_stop.get(key,()),self.walking_by_stop.get(key,()),self.inbound_by_stop.get(key,()))
        for pid in sorted(candidates):
            p=self.portions[pid]
            g=self.groups[p.root];leg=g.legs[p.leg]
            if p.leg+1<len(g.legs) and p.state in ('boarding','onboard','alighting'):
                following=g.legs[p.leg+1]
                if (following.origin,following.service)==(platform,service):
                    inbound+=p.count
                    row=next(r for r in self.trips[p.train] if r['stop_id']==leg.destination)
                    scheduled=self.duties[p.train]['service_epoch_utc_s']+row['arrival_s']
                    estimate=(arrival_estimates or {}).get((p.train,leg.destination),max(self.now,scheduled))
                    if p.state=='alighting':estimate=max(self.now,self.alighting_until[p.train])
                    else:estimate+=p.count/self.rate_at_stop('alighting',p.train,leg.destination)
                    estimates.append(max(0.,estimate-self.now)+g.walking_estimate_s[p.leg])
            if leg.origin!=platform or leg.service!=service:continue
            if p.state=='waiting':waiting+=p.count
            elif p.state=='walking':
                walking+=p.count;estimates.append(max(0.,p.walk_started_s+g.walking_estimate_s[p.leg-1]-self.now))
        return dict(waiting=waiting,walking=walking,inbound=inbound,in_transit=walking+inbound,
                    estimated_walk_remaining_s=min(estimates) if estimates else 0.)

    def summary(self):
        total=sum(self.scored_counts.values());done=self.scored_counts['completed']
        return dict(requested_passengers=total,completed_passengers=done,unfinished_passengers=total-done,
                    successful_connections=self.successes,person_seconds=self.person_seconds)

    def detailed_summary(self):
        return dict(**self.summary(),
                    state_counts=dict(sorted(self.scored_counts.items())),
                    all_state_counts=dict(sorted(self.state_counts.items())),
                    total_all_passengers=sum(self.state_counts.values()),
                    active_portions_in_memory=len(self.portions),
                    splits=self.split)

    def export(self,path):
        self.audit_counts()
        data=dict(now_s=self.now,**self.detailed_summary())
        Path(path).write_text(json.dumps(data,indent=2)+'\n')
        return data

    def begin_scoring(self,time):
        if time!=self.now:raise ValueError('Scoring boundary must match physical time')
        self.scored_start_s=time
        if self.arrival_stream is None:
            self.scored_roots={g.id for g in self.groups.values() if g.arrival_s>=time}
        else:
            self.scored_roots=None
        self.scored_counts=Counter()
        self._archived_scored_completed_count=0
        for p in self.portions.values():
            if self._is_scored_portion(p):self.scored_counts[p.state]+=p.count
        if self.arrival_stream is not None:
            scored_total=int(self.arrival_stream.count_from(time))
            self._stream_scored_loaded_count=sum(
                g.count for g in self.groups.values() if g.arrival_s>=time
            )
            self.scored_counts['not_started']+=scored_total-self._stream_scored_loaded_count
        self.person_seconds=0.;self.successes=0
        self.vehicle_successes=Counter();self.vehicle_person_seconds=defaultdict(float)

    def snapshot(self):
        return dict(now=self.now,person_seconds=self.person_seconds,successes=self.successes,
            portions={k:asdict(v) for k,v in self.portions.items()},open=self.open,loads=dict(self.loads),
            events=self.events,departed=sorted(self.departed),alighting_until=self.alighting_until,
            boarding_until=dict(self.boarding_until),
            vehicle_loads=dict(self.vehicle_loads),vehicle_alighting_until=self.vehicle_alighting_until,
            active_open=sorted(self.active_open),
            scored_roots=sorted(self.scored_roots) if self.scored_roots is not None else None)
