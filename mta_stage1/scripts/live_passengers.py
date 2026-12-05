"""Optional live bridge for one transfer location and one onward ride per group.

Only physical arrival callbacks open doors/start transfers. Passenger events
can delay a pending departure but never grant track access or move a train.
"""
from dataclasses import dataclass,asdict,replace
import json
from passengers import PassengerEngine,PassengerGroup,TrainVisit


@dataclass(frozen=True)
class IncomingTransfer:
    trip_id:str
    stop_id:str
    group:PassengerGroup
    alighting_s:float=0. # Group start is after this assumed inbound exit time.


class ExternalPassengers(PassengerEngine):
    def _close_when_ready(self,t):
        # The railway owns actual departure; the bridge gates it below.
        pass


class LiveTransfers:
    passenger_engine_class = ExternalPassengers

    def __init__(self,incoming,visits):
        self.incoming=tuple(incoming);self.visits=tuple(visits)
        self.engine=self.passenger_engine_class();self.links=[];self.opened=set();self.started_groups=set()
        self.inbound_ready={}
        for item in self.incoming:
            from passengers import finite
            if not finite(item.alighting_s):raise ValueError('Invalid inbound alighting time.')
            self.engine.add_group(item.group,external_start=True)
        for visit in self.visits:
            if visit.canceled or visit.arrivals or visit.request_s is not None:
                raise ValueError('Live visits take arrivals and departure requests from the railway.')
            self.engine.add_train(visit,external_events=True)
        for item in self.incoming:
            if item.group.intended_trip_id not in self.engine.trains:raise ValueError('Unknown intended trip.')

    def bind(self,sim):
        if hasattr(self,'sim'):raise RuntimeError('Create a fresh passenger bridge for each reset.')
        self.sim=sim;self.engine.now=sim.engine.now
        # Real L-line configuration must refer to existing trips and stops.
        if hasattr(sim,'duties'):
            duties={d['instance_id']:d for ds in sim.duties.values() for d in ds}
            def stops(trip):
                if trip not in duties:raise ValueError('Unknown physical trip: '+trip)
                return [r['stop_id'] for r in sim.times[duties[trip]['source_trip_id']]]
            for item in self.incoming:
                if item.stop_id not in stops(item.trip_id)[1:]:raise ValueError('Inbound transfer requires an actual arrival stop.')
            for visit in self.visits:
                route=stops(visit.trip_id)
                if visit.platform_id not in route[1:-1]:raise ValueError('First live example requires an intermediate transfer stop.')
                later=route[route.index(visit.platform_id)+1:]
                if any(g.destination_stop not in later for g in self.engine.groups.values()
                       if g.service_id==visit.service_id and g.platform_id==visit.platform_id):
                    raise ValueError('Onward destination must follow the transfer stop.')
        sim.passenger_bridge=self

    def stop(self,trip,stop,time,departure):
        t=self.engine.trains.get(trip)
        if t is None or t.visit.platform_id!=stop:return
        if trip in self.opened:raise ValueError('Repeated transfer stop is not supported.')
        self.opened.add(trip)
        # Keep the declared scheduled departure for fallback ordering; use the
        # actual arrival and railway's earliest departure for live events.
        t.visit=replace(t.visit,open_s=time)
        self.engine._schedule(time,1,'open:'+trip,'open',trip)
        self.engine._schedule(departure,3,'request:'+trip,'request',trip)
        self.links.append(dict(event='physical_stop',trip_id=trip,stop_id=stop,time_s=time,departure_request_s=departure))

    def arrive(self,trip,stop,time):
        for item in self.incoming:
            if (item.trip_id,item.stop_id)!=(trip,stop):continue
            gid=item.group.group_id
            if gid in self.started_groups:raise ValueError('Repeated inbound arrival.')
            self.started_groups.add(gid)
            start=time+item.alighting_s
            self.inbound_ready[trip]=max(start,self.inbound_ready.get(trip,time))
            self.engine.groups[gid]=replace(item.group,start_s=start)
            self.engine._schedule(start,1,'transfer:'+gid+'/0000','transfer',gid+'/0000')
            self.links.append(dict(event='physical_inbound_arrival',trip_id=trip,stop_id=stop,time_s=time,group_id=gid,walking_start_s=start))
        t=self.engine.trains.get(trip)
        if t:
            for pid in t.boarded:
                p=self.engine.portions[pid]
                if self.engine.groups[p.root_id].destination_stop==stop:
                    self.engine._schedule(time,1,'destination:'+pid,'destination',trip,pid,stop)
                    self.links.append(dict(event='physical_destination_arrival',trip_id=trip,stop_id=stop,time_s=time,portion_id=pid))

    def advance(self,time):
        self.engine.run(time)
        # Adjust only departure readiness. All occupancy/speed rules stay in
        # the railway. Original pending age is retained for delay accounting.
        for vehicle,(task,age) in self.sim.engine.pending.items():
            if not task.label.startswith('service:'):continue
            previous=task.earliest
            trip=task.label[8:].rsplit(':',1)[0];t=self.engine.trains.get(trip)
            task.earliest=max(task.earliest,self.inbound_ready.get(trip,time))
            if task.earliest>previous and task.earliest>time:
                self.sim.engine.event(task.earliest,2,'wake',vehicle,None)
            previous=task.earliest
            if t is None:continue
            ready=max([time]+[end for (iid,_),end in self.engine._alight_until.items() if iid==trip])
            if t.opened and not t.closed:
                ready=max(ready,t.visit.open_s+t.visit.minimum_stop_s)
                if t.busy or not t.ready:
                    ends=[e.time_s for _,_,_,e in self.engine._queue
                          if e.kind in ('board_done','ready') and e.payload[0]==trip]
                    if not ends:raise RuntimeError('Passenger service has no completion event.')
                    ready=max(ready,max(ends))
            task.earliest=max(task.earliest,ready)
            if task.earliest>previous and task.earliest>time:
                self.sim.engine.event(task.earliest,2,'wake',vehicle,None)

    def next_time(self,cutoff):
        return min(cutoff,self.engine._queue[0][0]) if self.engine._queue else cutoff

    def dispatched(self,before):
        for vehicle,label in before.items():
            if vehicle in self.sim.engine.pending or not label.startswith('service:'):continue
            trip=label[8:].rsplit(':',1)[0];t=self.engine.trains.get(trip)
            if t and t.opened and not t.closed:
                self.engine._schedule(self.sim.engine.now,6,'close:'+trip,'close',trip)
                self.links.append(dict(event='physical_departure',trip_id=trip,time_s=self.sim.engine.now))
        self.engine.run(self.sim.engine.now)

    def export(self,path):
        result=dict(summary=self.engine.summary(),passengers=[asdict(p) for p in self.engine.portions.values()],
                    groups=[asdict(g) for g in self.engine.groups.values()],visits=[asdict(v) for v in self.visits],
                    incoming=[asdict(i) for i in self.incoming],timeline=self.engine.timeline,physical_links=self.links,
                    scope='One transfer location and one onward ride per group; supplied demand, walking times and capacities.')
        path.write_text(json.dumps(result,indent=2)+'\n')
        return result
