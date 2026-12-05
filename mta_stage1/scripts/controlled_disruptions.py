"""Opt-in deterministic stop orders for small passenger-service experiments.

These are temporary operating restrictions, not a random failure generator.
An order may start on a pending or moving passenger service. Empty movements
are deliberately out of scope and are reported as not applied.
"""
from dataclasses import dataclass
import math


@dataclass(frozen=True)
class StopOrder:
    name: str
    vehicle: str
    start_s: float
    end_s: float

    def __post_init__(self):
        if (not self.name or not self.vehicle or
                not all(math.isfinite(t) for t in (self.start_s,self.end_s)) or
                not 0<=self.start_s<self.end_s):
            raise ValueError('Stop orders require names and finite increasing nonnegative times')


class ControlledStops:
    def __init__(self,engine,orders):
        if getattr(engine,'controlled_stops',None):raise ValueError('A stop manager is already attached')
        orders=tuple(orders)
        if len({o.name for o in orders})!=len(orders):raise ValueError('Duplicate stop order')
        if any(o.start_s<engine.now for o in orders):raise ValueError('Stop order starts in the past')
        self.engine=engine;self.active={};self.history=[]
        # Install first so same-time onset is visible to the first observation.
        engine.controlled_stops=self
        for order in orders:
            if order.start_s==engine.now:self.handle('start',order)
            else:engine.event(order.start_s,-1,'controlled_stop',order.vehicle,('start',order))
            engine.event(order.end_s,-1,'controlled_stop',order.vehicle,('end',order))

    def blocked(self,vehicle):
        return any(order.vehicle==vehicle for order in self.active.values())

    def handle(self,kind,order):
        e=self.engine;v=order.vehicle;task=None;speed=0.
        if v in e.pending:task=e.pending[v][0]
        for motion in (e.rolling,e.service_motion):
            if motion and v in motion.states:
                state=motion.states[v];task=state['task'];speed=state['speed']
        applied=bool(task and task.label.startswith('service:'))
        if kind=='start':
            if applied:self.active[order.name]=order
        else:applied=self.active.pop(order.name,None) is not None
        self.history.append(dict(name=order.name,vehicle_id=v,event=kind,time_s=e.now,
            status='applied' if applied else 'not_applied',
            task=task.label if task else None,speed_m_s=speed))
