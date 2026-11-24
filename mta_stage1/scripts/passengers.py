"""Counted passenger transfers driven by supplied train-stop events.

This standalone component does not change the physical railway simulator.
Times are seconds; rates are people/second; capacities/counts are whole people.
Groups share walking time and are split only when capacity requires it.
"""
from dataclasses import dataclass,field,replace
from collections import Counter
import heapq,math

@dataclass(frozen=True)
class PassengerGroup:
    group_id:str
    count:int
    start_s:float  # Already off the inbound train; its alighting is upstream.
    walk_s:float
    platform_id:str
    service_id:str
    intended_trip_id:str
    destination_stop:str

@dataclass(frozen=True)
class TrainVisit:
    trip_id:str
    service_id:str
    platform_id:str
    open_s:float
    departure_s:float
    capacity:int
    initial_occupancy:int=0
    alighting_count:int=0
    boarding_rate:float=1.
    alighting_rate:float=1.
    minimum_stop_s:float=0.
    stops:tuple[str,...]=('destination',)
    arrivals:tuple[tuple[str,float],...]=()
    canceled:bool=False
    request_s:float|None=None

@dataclass(frozen=True)
class SimEvent:
    time_s:float
    phase:int
    stable_id:str
    kind:str
    payload:tuple

@dataclass
class PassengerPortion:
    portion_id:str
    root_id:str
    count:int
    state:str='not_started'
    walk_completed_s:float|None=None
    board_started_s:float|None=None
    board_completed_s:float|None=None
    boarded_trip:str|None=None
    departed_s:float|None=None
    completed_s:float|None=None
    connection_outcome:str|None=None
    miss_reason:str|None=None

@dataclass
class TrainState:
    visit:TrainVisit
    load:int
    reserved:int=0
    opened:bool=False
    ready:bool=False
    requested:bool=False
    closed:bool=False
    busy:str|None=None
    boarded:list[str]=field(default_factory=list)
    departed_s:float|None=None


def finite(value,positive=False):
    return not isinstance(value,bool) and isinstance(value,(int,float)) and math.isfinite(value) and (value>0 if positive else value>=0)

def whole(value,positive=False):
    return type(value) is int and (value>0 if positive else value>=0)

class PassengerEngine:
    # Subphases finish committed boarding before starting new boarding.
    # Departure requests stop new boarding; closure comes after completions.
    PERSON_STATES=('walking','waiting','boarding','onboard','alighting')
    def __init__(self):
        self.now=0.;self.groups={};self.portions={};self.trains={};self.timeline=[]
        self.person_seconds={k:0. for k in self.PERSON_STATES}
        self._queue=[];self._event_keys={};self._splits={};self._alight_until={};self.started=False
    def _schedule(self,time,phase,key,kind,*payload):
        if not finite(time) or time<self.now:raise ValueError('Event time must be finite and not in the past.')
        event=SimEvent(time,phase,key,kind,tuple(payload));identity=(time,phase,key)
        if identity in self._event_keys:
            if self._event_keys[identity]!=event:raise ValueError('Conflicting event identity.')
            return
        self._event_keys[identity]=event;heapq.heappush(self._queue,(time,phase,key,event))
    def _future(self,duration):
        end=self.now+duration
        if not math.isfinite(end) or end<=self.now:raise ValueError('Service duration is outside clock precision.')
        return end
    def _emit(self,event,**values):self.timeline.append(dict(time_s=self.now,event=event,**values))
    def add_group(self,group,external_start=False):
        if self.started:raise RuntimeError('Declare passenger groups before running a scenario.')
        if not group.group_id or group.group_id in self.groups:raise ValueError('Passenger group IDs must be unique.')
        if not whole(group.count,True) or not finite(group.start_s) or not finite(group.walk_s) or not math.isfinite(group.start_s+group.walk_s):raise ValueError('Invalid passenger count or time.')
        if not all(isinstance(v,str) and v for v in [group.group_id,group.platform_id,group.service_id,group.intended_trip_id,group.destination_stop]):raise ValueError('Passenger identifiers must be nonempty strings.')
        self.groups[group.group_id]=group;self._splits[group.group_id]=0
        pid=group.group_id+'/0000';self.portions[pid]=PassengerPortion(pid,group.group_id,group.count)
        if not external_start:self._schedule(group.start_s,1,'transfer:'+pid,'transfer',pid)
    def add_train(self,visit,external_events=False):
        if self.started:raise RuntimeError('Declare train visits before running a scenario.')
        if not all(isinstance(v,str) and v for v in [visit.trip_id,visit.service_id,visit.platform_id]) or visit.trip_id in self.trains:raise ValueError('Train visit IDs must be unique and nonempty.')
        if not all(whole(x) for x in [visit.capacity,visit.initial_occupancy,visit.alighting_count]) or not 0<=visit.alighting_count<=visit.initial_occupancy<=visit.capacity:raise ValueError('Invalid capacity or initial load.')
        if not all(finite(x) for x in [visit.open_s,visit.departure_s,visit.minimum_stop_s]) or visit.departure_s<visit.open_s:raise ValueError('Invalid train times.')
        if not finite(visit.boarding_rate,True) or not finite(visit.alighting_rate,True):raise ValueError('Boarding and alighting rates must be positive.')
        request=visit.departure_s if visit.request_s is None else visit.request_s
        if not finite(request) or request<visit.departure_s:raise ValueError('Departure request cannot precede scheduled departure.')
        if len(set(visit.stops))!=len(visit.stops) or len({s for s,t in visit.arrivals})!=len(visit.arrivals):raise ValueError('Duplicate destination stop.')
        if any(s not in visit.stops or not finite(t) or t<visit.departure_s for s,t in visit.arrivals):raise ValueError('Invalid onward arrival.')
        self.trains[visit.trip_id]=TrainState(visit,visit.initial_occupancy)
        if external_events:return
        if visit.canceled:self._schedule(visit.open_s,0,'cancel:'+visit.trip_id,'cancel',visit.trip_id)
        else:
            self._schedule(visit.open_s,1,'open:'+visit.trip_id,'open',visit.trip_id)
            self._schedule(request,3,'request:'+visit.trip_id,'request',visit.trip_id)
    def _notify(self,platform):
        for trip,t in sorted(self.trains.items()):
            if t.visit.platform_id==platform and t.opened and not t.closed:
                self._schedule(self.now,5,'board:'+trip,'board',trip)
    def _mark_misses(self,t,reason=None):
        for p in sorted(self.portions.values(),key=lambda x:x.portion_id):
            g=self.groups[p.root_id]
            if g.intended_trip_id!=t.visit.trip_id or p.connection_outcome is not None:continue
            if p.boarded_trip==t.visit.trip_id and p.state in ['boarding','onboard','alighting','completed']:continue
            why=reason or ('skips_destination' if g.destination_stop not in t.visit.stops else 'walking_not_complete' if p.state in ['not_started','walking'] else 'capacity' if t.load+t.reserved>=t.visit.capacity else 'departure_cutoff')
            p.connection_outcome='miss';p.miss_reason=why
            self._emit('connection_missed',portion_id=p.portion_id,count=p.count,trip_id=t.visit.trip_id,reason=why)
        self._notify(t.visit.platform_id)
    def _eligible(self,p,t):
        g=self.groups[p.root_id];v=t.visit
        return (p.state=='waiting' and g.platform_id==v.platform_id and g.service_id==v.service_id and g.destination_stop in v.stops
                and (g.intended_trip_id==v.trip_id or (p.connection_outcome=='miss' and v.departure_s>=self.trains[g.intended_trip_id].visit.departure_s)))
    def _close_when_ready(self,t):
        if t.requested and t.ready and not t.closed and t.busy is None:
            self._schedule(max(self.now,t.visit.open_s+t.visit.minimum_stop_s),6,'close:'+t.visit.trip_id,'close',t.visit.trip_id)
    def _board(self,t):
        if not t.ready or t.requested or t.closed or t.busy is not None:return
        space=t.visit.capacity-t.load-t.reserved
        if space<=0:return
        eligible=sorted((p for p in self.portions.values() if self._eligible(p,t)),key=lambda p:(p.walk_completed_s,p.root_id,p.portion_id))
        if not eligible:return
        p=eligible[0];count=min(p.count,space);end=self._future(count/t.visit.boarding_rate)
        if count<p.count:
            p.count-=count;self._splits[p.root_id]+=1;pid=p.root_id+f'/{self._splits[p.root_id]:04d}'
            p=replace(p,portion_id=pid,count=count);self.portions[pid]=p
            self._emit('group_split',root_id=p.root_id,boarding_count=count,remaining_count=self.portions[eligible[0].portion_id].count)
        p.state='boarding';p.boarded_trip=t.visit.trip_id;p.board_started_s=self.now
        t.reserved+=p.count;t.busy=p.portion_id
        self._emit('boarding_started',portion_id=p.portion_id,count=p.count,trip_id=t.visit.trip_id,completion_s=end)
        self._schedule(end,4,'board_done:'+p.portion_id,'board_done',t.visit.trip_id,p.portion_id)
    def _advance(self,time):
        dt=time-self.now
        if dt<0:raise ValueError('Cannot move time backwards.')
        for p in sorted(self.portions.values(),key=lambda p:p.portion_id):
            if p.state in self.person_seconds:self.person_seconds[p.state]+=p.count*dt
        self.now=time
    def _handle(self,e):
        kind=e.kind
        if kind=='transfer':
            p=self.portions[e.payload[0]];g=self.groups[p.root_id];p.state='walking'
            self._emit('walking_started',portion_id=p.portion_id,count=p.count,completion_s=self.now+g.walk_s)
            self._schedule(self.now+g.walk_s,2,'walk_done:'+p.portion_id,'walk_done',p.portion_id)
        elif kind=='walk_done':
            p=self.portions[e.payload[0]];p.state='waiting';p.walk_completed_s=self.now
            self._emit('platform_reached',portion_id=p.portion_id,count=p.count);self._notify(self.groups[p.root_id].platform_id)
        elif kind=='cancel':
            t=self.trains[e.payload[0]];t.closed=True;self._emit('train_canceled',trip_id=t.visit.trip_id);self._mark_misses(t,'canceled')
        elif kind=='open':
            t=self.trains[e.payload[0]];t.opened=True;self._emit('train_arrived',trip_id=t.visit.trip_id)
            if t.visit.alighting_count:self._schedule(self._future(t.visit.alighting_count/t.visit.alighting_rate),1,'ready:'+t.visit.trip_id,'ready',t.visit.trip_id)
            else:t.ready=True;self._notify(t.visit.platform_id)
        elif kind=='ready':
            t=self.trains[e.payload[0]];t.load-=t.visit.alighting_count;t.ready=True
            self._emit('alighting_finished',trip_id=t.visit.trip_id,count=t.visit.alighting_count)
            self._notify(t.visit.platform_id);self._close_when_ready(t)
        elif kind=='request':
            t=self.trains[e.payload[0]];t.requested=True;self._emit('departure_requested',trip_id=t.visit.trip_id)
            # A person can miss their intended connection once, yet be left
            # behind by several subsequent trains. Preserve both facts.
            for p in sorted(self.portions.values(),key=lambda p:p.portion_id):
                if self._eligible(p,t):
                    self._emit('left_behind',portion_id=p.portion_id,root_id=p.root_id,count=p.count,
                               trip_id=t.visit.trip_id,reason='capacity' if t.load+t.reserved>=t.visit.capacity else 'departure_cutoff')
            self._mark_misses(t);self._close_when_ready(t)
        elif kind=='board':self._board(self.trains[e.payload[0]])
        elif kind=='board_done':
            trip,pid=e.payload;t=self.trains[trip];p=self.portions[pid]
            assert t.busy==pid and p.state=='boarding'
            t.busy=None;t.reserved-=p.count;t.load+=p.count;t.boarded.append(pid)
            p.state='onboard';p.board_completed_s=self.now
            if trip==self.groups[p.root_id].intended_trip_id:
                assert p.connection_outcome is None;p.connection_outcome='success'
            self._emit('boarding_finished',portion_id=pid,count=p.count,trip_id=trip)
            self._notify(t.visit.platform_id);self._close_when_ready(t)
        elif kind=='close':
            t=self.trains[e.payload[0]]
            if t.closed:return
            assert t.requested and t.ready and t.busy is None
            t.closed=True;t.departed_s=self.now;self._emit('train_departed',trip_id=t.visit.trip_id,load=t.load)
            arrivals=dict(t.visit.arrivals);delay=self.now-t.visit.departure_s
            for pid in t.boarded:
                p=self.portions[pid];p.departed_s=self.now;stop=self.groups[p.root_id].destination_stop
                if stop in arrivals:self._schedule(arrivals[stop]+delay,1,'destination:'+pid,'destination',t.visit.trip_id,pid,stop)
        elif kind=='destination':
            trip,pid,stop=e.payload;t=self.trains[trip];p=self.portions[pid];key=(trip,stop)
            start=max(self.now,self._alight_until.get(key,self.now));end=start+p.count/t.visit.alighting_rate
            if not math.isfinite(end) or end<=start:raise ValueError('Invalid destination alighting duration.')
            self._alight_until[key]=end
            if start==self.now:p.state='alighting'
            else:self._schedule(start,1,'alight_start:'+pid,'alight_start',pid)
            self._schedule(end,1,'completed:'+pid,'completed',trip,pid)
        elif kind=='alight_start':self.portions[e.payload[0]].state='alighting'
        elif kind=='completed':
            trip,pid=e.payload;p=self.portions[pid];assert p.state=='alighting'
            p.state='completed';p.completed_s=self.now;self.trains[trip].load-=p.count
            self._emit('journey_completed',portion_id=pid,count=p.count,trip_id=trip)
        else:raise ValueError('Unknown passenger event.')
    def _audit(self):
        counts=Counter()
        for p in self.portions.values():
            assert whole(p.count,True);counts[p.root_id]+=p.count
        assert counts==Counter({k:g.count for k,g in self.groups.items()})
        for t in self.trains.values():assert 0<=t.load and 0<=t.reserved and t.load+t.reserved<=t.visit.capacity
    def run(self,until):
        if not finite(until) or until<self.now:raise ValueError('Invalid cutoff.')
        if not self.started:
            for g in self.groups.values():
                if g.intended_trip_id not in self.trains:raise ValueError('Unknown intended trip.')
            self.started=True
        while self._queue and self._queue[0][0]<=until:
            time,phase,key,event=heapq.heappop(self._queue);self._advance(time);self._handle(event);self._audit()
        self._advance(until);self._audit();return self.summary()
    def summary(self):
        states={k:0 for k in ('not_started',*self.PERSON_STATES,'completed')}
        for p in self.portions.values():states[p.state]+=p.count
        total=sum(g.count for g in self.groups.values())
        return dict(time_s=self.now,requested_passengers=total,accounted_passengers=sum(states.values()),states=states,
            successful_connections=sum(p.count for p in self.portions.values() if p.connection_outcome=='success'),
            missed_connections=sum(p.count for p in self.portions.values() if p.connection_outcome=='miss'),
            unresolved_connections=sum(p.count for p in self.portions.values() if p.connection_outcome is None),
            completed_passengers=states['completed'],unfinished_passengers=total-states['completed'],person_seconds=dict(self.person_seconds))
