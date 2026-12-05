"""Seeded entry closures and physical-vehicle mileage failures.

Rates/durations are experiment inputs, not estimates of actual MTA reliability.
Failure crossings take effect at the end of the native motion step; physical
braking then applies. The recorded overshoot quantifies this approximation.
"""
from dataclasses import dataclass
from collections import defaultdict
import hashlib,math,random
from controlled_disruptions import ControlledStops,StopOrder


def stream(seed,name):
    return random.Random(int.from_bytes(hashlib.sha256(f'{seed}:{name}'.encode()).digest(),'big'))


@dataclass(frozen=True)
class EntryClosure:
    name:str
    part:str
    start_s:float
    end_s:float
    announcement_s:float|None=None

    def __post_init__(self):
        if not self.name or not self.part or not all(math.isfinite(x) for x in (self.start_s,self.end_s)) or not 0<=self.start_s<self.end_s:
            raise ValueError('Invalid entry-closure interval')
        if self.announcement_s is not None and (not math.isfinite(self.announcement_s) or self.announcement_s<self.start_s):
            raise ValueError('Announcement must be at or after physical onset')


def entry_events(periods,part,repair_mean_s,seed,announcement_delay_s=0):
    if not math.isfinite(repair_mean_s) or repair_mean_s<=0:raise ValueError('Positive repair mean required')
    if not math.isfinite(announcement_delay_s) or announcement_delay_s<0:raise ValueError('Nonnegative announcement delay required')
    arrivals=stream(seed,'entry-arrivals:'+part);repairs=stream(seed,'entry-repairs:'+part)
    events=[];previous=-math.inf
    for start,end,rate in periods:
        if not all(math.isfinite(x) for x in (start,end,rate)) or not 0<=start<end or rate<0 or start<previous:
            raise ValueError('Invalid or overlapping rate periods')
        previous=end
        if rate==0:continue
        time=start+arrivals.expovariate(rate/3600)
        while time<end:
            events.append(EntryClosure(f'entry-{part}-{len(events)}',part,time,time+repairs.expovariate(1/repair_mean_s),time+announcement_delay_s))
            time+=arrivals.expovariate(rate/3600)
    return events


class Mileage:
    def __init__(self,seed,cars,mean_car_miles,repair_mean_s):
        counts=cars.values() if isinstance(cars,dict) else [cars]
        if not cars or any(type(x) is not int or x<=0 for x in counts):raise ValueError('Positive integer car count required')
        if mean_car_miles is not None and (not math.isfinite(mean_car_miles) or mean_car_miles<=0):raise ValueError('Invalid mileage mean')
        if not math.isfinite(repair_mean_s) or repair_mean_s<=0:raise ValueError('Invalid repair mean')
        self.seed=seed;self.cars=dict(cars) if isinstance(cars,dict) else cars;self.mean=mean_car_miles;self.repair_mean=repair_mean_s
        self.total=defaultdict(float);self.next_failure={};self.counts=defaultdict(int);self.streams={}

    def rng(self,vehicle,kind):
        key=(vehicle,kind)
        if key not in self.streams:self.streams[key]=stream(self.seed,f'{vehicle}:{kind}')
        return self.streams[key]

    def travel(self,vehicle,distance_m):
        if not math.isfinite(distance_m) or distance_m<0:raise ValueError('Invalid distance')
        if isinstance(self.cars,dict) and vehicle not in self.cars:raise ValueError(f'Missing car count: {vehicle}')
        cars=self.cars[vehicle] if isinstance(self.cars,dict) else self.cars
        self.total[vehicle]+=distance_m*cars/1609.344
        hits=[]
        if self.mean is None:return hits
        if vehicle not in self.next_failure:self.next_failure[vehicle]=self.rng(vehicle,'failure').expovariate(1/self.mean)
        while self.total[vehicle]>=self.next_failure[vehicle]:
            threshold=self.next_failure[vehicle];index=self.counts[vehicle];self.counts[vehicle]+=1
            hits.append(dict(vehicle_id=vehicle,index=index,threshold_car_miles=threshold,
                exposure_car_miles=self.total[vehicle],overshoot_m=(self.total[vehicle]-threshold)*1609.344/cars,
                repair_s=self.rng(vehicle,'repair').expovariate(1/self.repair_mean)))
            self.next_failure[vehicle]+=self.rng(vehicle,'failure').expovariate(1/self.mean)
        return hits


class Disruptions(ControlledStops):
    def __init__(self,engine,gates=(),seed=7,cars=8,mean_car_miles=None,repair_mean_s=120,incidents_until=math.inf):
        gates=tuple(gates)
        if len({g.name for g in gates})!=len(gates) or any(g.start_s<engine.now for g in gates):raise ValueError('Invalid gate schedule')
        if getattr(engine,'controlled_stops',None):raise ValueError('A disruption manager is already attached')
        super().__init__(engine,[])
        from terminal_control import ServiceMotion
        if engine.service_motion is None:engine.service_motion=ServiceMotion(engine)
        engine.disruptions=self
        self.interruptible_empty=True;self.gates={};self.gate_history=[];self.failures=[];self.pending_hits=[]
        self.incidents_until=incidents_until
        self.mileage=Mileage(seed,cars,mean_car_miles,repair_mean_s)
        for g in gates:
            if g.start_s>=incidents_until:continue
            if g.start_s==engine.now:self.gate_event('start',g)
            else:engine.event(g.start_s,-1,'entry_closure',g.name,('start',g))
            engine.event(g.end_s,-1,'entry_closure',g.name,('end',g))

    def gate_event(self,kind,gate):
        if kind=='start':self.gates[gate.name]=gate
        else:self.gates.pop(gate.name,None)
        self.gate_history.append(dict(name=gate.name,event=kind,time_s=self.engine.now,part=gate.part))

    def route_blocked(self,routes,*,announced_only=False):
        parts={s['part_id'] for route in routes for s in route.segments}
        return any(g.part in parts and (not announced_only or
            self.engine.now >= (g.start_s if g.announcement_s is None else g.announcement_s))
            for g in self.gates.values())

    def travel(self,vehicle,distance):
        self.pending_hits.extend(self.mileage.travel(vehicle,distance))

    def flush(self):
        e=self.engine
        for hit in self.pending_hits:
            if e.now>=self.incidents_until:continue
            v=hit['vehicle_id'];name=f"failure-{v}-{hit['index']}"
            order=StopOrder(name,v,e.now,e.now+hit['repair_s'])
            self.active[name]=order
            self.history.append(dict(name=name,vehicle_id=v,event='start',time_s=e.now,status='applied'))
            e.event(order.end_s,-1,'controlled_stop',v,('end',order))
            self.failures.append(dict(hit,time_s=e.now,end_s=order.end_s))
        self.pending_hits.clear()
