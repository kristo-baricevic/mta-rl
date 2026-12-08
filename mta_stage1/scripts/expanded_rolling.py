"""Spacing protection over prescribed multi-piece expanded-service paths.

Uses the existing analytical speed-limit/braking calculation and shared resource
ownership. A train reserves its stopping distance and a clear exit before
entering a junction. It does not reserve an entire long empty journey. Existing
L vehicles retain the original Rolling implementation unchanged.
"""
import bisect
import math
from rolling_motion import Rolling,Trace
from terminal_control import advance_route


def window(route,start,end):
    if not hasattr(route,'ordered_spans'):
        route.ordered_spans=sorted((a,b,r) for r,(a,b) in route.spans.items())
        route.span_starts=[a for a,_,_ in route.ordered_spans]
        route.maximum_span=max((b-a for a,b,_ in route.ordered_spans),default=0)
    lo=bisect.bisect_left(route.span_starts,start-route.maximum_span-1e-7)
    hi=bisect.bisect_right(route.span_starts,end+1e-7)
    return [(a,b,r) for a,b,r in route.ordered_spans[lo:hi] if b>=start-1e-7]


def clipped(segments,limit):
    result=[];cursor=0.
    for s in segments:
        if cursor>=limit-1e-8:break
        distance=min(s['length_m'],limit-cursor);sign=1 if s['to_m']>s['from_m'] else -1
        result.append(dict(s,length_m=distance,to_m=s['from_m']+sign*distance));cursor+=distance
    return result


def junction_windows(route,start,end):
    """Keep adjacent switches together if a train cannot fit between them."""
    if not hasattr(route,'junction_windows'):
        cell_spans=[(ra,rb,route.p.margin_for(r[1])/2) for r,(ra,rb) in route.spans.items() if r[0]=='cell']
        merged=[]
        for a,b in sorted((a,b) for r,(a,b) in route.spans.items() if r[0]=='switch'):
            a_eff=a
            for ra,rb,mhalf in cell_spans:
                if a-mhalf-1e-5<=ra<a_eff and rb>=a-1e-5:
                    a_eff=ra
            if merged and a_eff<=merged[-1][1]+1e-7:
                merged[-1]=(merged[-1][0],max(b,merged[-1][1]))
            else:merged.append((a_eff,b))
        route.junction_windows=merged
    return [(a,b) for a,b in route.junction_windows if a<=end+1e-7 and b>=start-1e-7]


def junction_window_resources(route,start,end):
    """Cached (enter, leave, frozenset_resources) tuples for junction windows overlapping [start, end]."""
    res=getattr(route,'_junction_window_res',None)
    if res is None:
        res=[(a,b,frozenset(r for _,_,r in window(route,a,b))) for a,b in junction_windows(route,0.,route.distance)]
        route._junction_window_res=res
    if not res:return ()
    return [(a,b,rs) for a,b,rs in res if a<=end+1e-7 and b>=start-1e-7]


def end_berth_window(route,protection):
    """Any parked-end cells outside route.spans (e.g. behind a converging merge)."""
    if not hasattr(route,'end_berth_extra'):
        extra=protection.parked(*route.end,vehicle=route.vehicle)-set(route.spans)
        if not extra:
            route.end_berth_extra=(None,frozenset())
        else:
            pad=route.length/2+protection.margin_for(route.end[0])/2
            enter=max(0.,route.distance-pad)
            juncs=junction_windows(route,enter,route.distance)
            if juncs:
                enter=min(enter,juncs[0][0])
            route.end_berth_extra=(enter,frozenset(extra))
    return route.end_berth_extra


class ExpandedRolling(Rolling):
    def __init__(self,engine,parts,vehicles):
        super().__init__(engine,parts);self.expanded_vehicles=set(vehicles);self.speed_errors=[]

    def eligible(self,task,phases,route):
        if route.vehicle not in self.expanded_vehicles:return super().eligible(task,phases,route)
        return len(phases)==1 and bool(phases[0]['segments'])

    def completion_interval(self,dt):
        """End the engine interval at an expanded train's physical arrival.

        Otherwise an unrelated event changes the rounding of arrivals and
        adds artificial time to each subsequent station stop. This only
        proposes an event boundary; advance still enforces all protection.
        """
        if dt<=0:return dt
        for v,s in self.states.items():
            if not s.get('expanded') or s['halted']:continue
            accel,brake=self.e.kinematics(v);route=s['route']
            remaining=route.distance-s['x']
            if remaining>s['speed']*dt+.5*accel*dt*dt+1e-7:continue
            if getattr(self.e,'controlled_stops',None) and self.e.controlled_stops.blocked(v):continue
            dx,speed,pieces=advance_route(route.segments,s['x'],s['speed'],s['fraction'],dt,accel,brake)
            if remaining-dx<1e-7 and speed<1e-7:
                moving=[b for a,b,_,u,acc in pieces if u>1e-8 or abs(acc)>1e-8]
                if moving:dt=min(dt,max(1e-6,max(moving)))
        return dt

    def start(self,v,task,age,route,speed_fraction=None,choice=0):
        if v not in self.expanded_vehicles:return super().start(v,task,age,route,speed_fraction)
        fraction=1. if speed_fraction is None else speed_fraction
        if speed_fraction is None and task.pace_to_target and task.target is not None:
            for f in (.25,.5,.75,1.):
                if self.e.now+self.e.motion_for(v,[dict(s,speed_cap_m_s=s['speed_cap_m_s']*f) for s in route.segments]).duration<=task.target:
                    fraction=f;break
        self.states[v]=dict(task=task,age=age,route=route,x=0.,speed=0.,fraction=fraction,
            halted=False,trace=None,record=None,trajectory=None,expanded=True,choice=choice)

    def advance(self,dt):
        if any(not s.get('expanded') for s in self.states.values()):
            all_states=self.states;self.states={v:s for v,s in all_states.items() if not s.get('expanded')}
            try:updates=super().advance(dt)
            finally:self.states=all_states
        else:
            updates=[]
        e=self.e;p=e.p;owner=p.owner
        coord=e.coordinator
        has_tick_cache=coord is not None and hasattr(coord,'begin_advance_tick')
        has_approach=coord is not None and hasattr(coord,'approach_limit')
        if has_tick_cache:coord.begin_advance_tick()
        try:
            for v,s in sorted(self.states.items()):
                if not s.get('expanded'):continue
                route=s['route'];x=s['x'];speed=s['speed'];accel,brake=e.kinematics(v)
                reach=min(route.distance,x+speed*dt+.5*accel*dt*dt+(speed+accel*dt)**2/(2*brake))
                nearby=window(route,x,reach);limit=route.distance
                if has_approach:
                    limit=min(limit,coord.approach_limit(v,s['task'],route,x,reach))
                for enter,leave,resource in nearby:
                    o=owner.get(resource)
                    if o is not None and o!=v:
                        b=enter-1e-5
                        if b<limit:limit=b
                junctions=junction_window_resources(route,x,reach)
                for enter,leave,jres in junctions:
                    # Claim the exit while still able to stop before entering.
                    for r in jres:
                        o=owner.get(r)
                        if o is not None and o!=v:
                            if enter>=x-1e-7:
                                b=enter-1e-5
                                if b<limit:limit=b
                            elif x==0 and speed==0 and s['record'] is None:
                                # A valid reversal position can touch the conservative
                                # junction envelope. Keep its existing body protection
                                # until the full exit is free, before starting motion.
                                limit=0.
                            break
                berth_enter,berth_extra=end_berth_window(route,p)
                if berth_extra and reach>=berth_enter-1e-7:
                    for r in berth_extra:
                        o=owner.get(r)
                        if o is not None and o!=v:
                            if berth_enter>=x-1e-7:
                                b=berth_enter-1e-5
                                if b<limit:limit=b
                            elif x==0 and speed==0 and s['record'] is None:limit=0.
                            break
                slack=limit-x-speed*speed/(2*brake)
                self.checks+=1;self.minimum_slack=min(self.minimum_slack,slack)
                assert slack>=-1e-4,dict(vehicle=v,x=x,speed=speed,limit=limit,slack=slack,
                    label=s['task'].label,start=route.start,end=route.end,
                    blockers=[dict(resource=r,enter=a,leave=b,owner=owner.get(r),
                        owner_position=e.positions.get(owner.get(r))) for a,b,r in nearby if owner.get(r,v)!=v][:8])
                if x==0 and speed==0 and s['record'] is None and limit<=1e-7:
                    # At an exact parking boundary or before an occupied crossover
                    # within half a train length, keep the existing parked
                    # protection while stationary; do not claim the occupied track.
                    assert p.parked(*route.start,vehicle=v)<=p.held[v],('Unprotected starting position',v)
                    self.blocked_seconds+=dt
                    continue
                blocked=s['halted'] or (getattr(e,'controlled_stops',None) and e.controlled_stops.blocked(v))
                dx,velocity,pieces=advance_route(clipped(route.segments,max(x,limit)),x,speed,
                    0. if blocked else s['fraction'],dt,accel,brake)
                newx=x+dx;stopx=newx+velocity*velocity/(2*brake)
                assert stopx<=limit+1e-4,(v,stopx,limit)
                resources={r for _,_,r in window(route,x,stopx)}
                for enter,leave,jres in junctions:
                    if enter<=stopx+1e-7:resources.update(jres)
                if berth_extra and berth_enter<=stopx+1e-7:
                    resources.update(berth_extra)
                assert p.can_acquire(v,resources),dict(vehicle=v,label=s['task'].label,x=x,newx=newx,speed=speed,
                    stopx=stopx,limit=limit,start=route.start,end=route.end,junctions=[(a,b) for a,b,_ in junctions],
                    blockers=[dict(resource=r,span=route.spans.get(r),owner=owner.get(r),
                        position=e.positions.get(owner.get(r)),owner_x=self.states.get(owner.get(r),{}).get('x'),
                        owner_label=getattr(self.states.get(owner.get(r),{}).get('task'),'label',None))
                        for r in sorted(resources) if owner.get(r,v)!=v])
                p.acquire(v,resources)
                if getattr(e,'disruptions',None):e.disruptions.travel(v,dx)
                if dx<1e-7:self.blocked_seconds+=dt
                if s['trace'] is None and dx>1e-8:
                    s['trace']=Trace();s['record']=dict(vehicle_id=v,label=s['task'].label,start_s=e.now,motion_start_s=e.now,end_s=None,choice=s.get('choice',0))
                    e.moves.append(s['record']);e.waits.append(dict(vehicle_id=v,label=s['task'].label,requested_s=s['age'],granted_s=e.now,wait_s=e.now-s['age']))
                    s['trajectory']=[v,e.now,e.now,route,s['trace']];e.trajectories.append(s['trajectory'])
                if s['trace'] is not None:s['trace'].append(pieces,dx,velocity);s['trajectory'][2]=e.now+dt
                # Independently check speed at every acceleration boundary.
                min_cap=getattr(route,'_min_speed_cap',None)
                if min_cap is None:
                    min_cap=min(seg['speed_cap_m_s'] for seg in route.segments)
                    route._min_speed_cap=min_cap
                for a,b,offset,u,acc in pieces:
                    for t in (a,b):
                        dt_p=t-a;speed_at=u+acc*dt_p
                        if speed_at<=min_cap+1e-5:continue
                        pos=x+offset+u*dt_p+.5*acc*dt_p*dt_p;cursor=0.
                        for segment in route.segments:
                            if cursor-1e-7<=pos<=cursor+segment['length_m']+1e-7 and speed_at>segment['speed_cap_m_s']+1e-5:
                                self.speed_errors.append((v,e.now+t,pos,speed_at,segment['speed_cap_m_s']))
                            cursor+=segment['length_m']
                assert not self.speed_errors,'Expanded physical speed limit exceeded'
                updates.append((v,newx,velocity))
        finally:
            if has_tick_cache:coord.end_advance_tick()
        return updates

    def finish_step(self,updates):
        legacy=[u for u in updates if not self.states[u[0]].get('expanded')]
        if legacy:super().finish_step(legacy)
        e=self.e;p=e.p;done=[]
        for v,x,speed in updates:
            if v not in self.states or not self.states[v].get('expanded'):continue
            s=self.states[v];route=s['route'];s['x']=x;s['speed']=speed;_,brake=e.kinematics(v)
            stopx=min(route.distance,x+speed*speed/(2*brake));nearby=window(route,x,stopx)
            keep={r for _,_,r in nearby}
            for enter,leave,jres in junction_window_resources(route,x,stopx):
                keep.update(jres)
            berth_enter,berth_extra=end_berth_window(route,p)
            if berth_extra and berth_enter<=stopx+1e-7:
                keep.update(berth_extra)
            e.positions[v]=route.point_at(x);p.release_except(v,keep)
            if route.distance-x<1e-6 and speed<1e-6 and not s['halted']:
                if getattr(e,'controlled_stops',None) and e.controlled_stops.blocked(v):continue
                p.park(v,*route.end);s['record']['end_s']=e.now;done.append((v,s['record']))
        for v,record in done:del self.states[v];e.next(v,record)
