"""Opt-in online service motion over already reserved terminal routes.

Empty movements and the default frozen simulator do not use this module.
"""
import math
from rolling_motion import Trace

def overdue_seconds(start,end,scheduled,actual):
    return max(0.,min(end,end if actual is None else actual)-max(start,scheduled))

def advance_route(segments,x,speed,fraction,dt,acceleration=1.,braking=1.1):
    """Analytical acceleration/braking prefix with downstream speed lookahead.

    A newly lowered request may be below current speed: brake physically until
    the requested profile is reachable. Physical route limits remain enforced.
    """
    assert 0<=fraction<=1 and dt>0
    remaining=[];cursor=0.
    for s in segments:
        end=cursor+s['length_m']
        if end>x+1e-8:remaining.append((end-max(x,cursor),s['speed_cap_m_s']*fraction))
        cursor=end
    if not remaining:return 0.,0.,[(0.,dt,0.,0.,0.)]
    caps=[c for _,c in remaining]
    bounds=[caps[0]]+[min(a,b) for a,b in zip(caps,caps[1:])]+[0.]
    for i in range(len(remaining)-1,-1,-1):
        bounds[i]=min(bounds[i],math.sqrt(bounds[i+1]**2+2*braking*remaining[i][0]))
    if speed>bounds[0]+1e-8 or fraction==0:
        duration=min(dt,speed/braking);dx=speed*duration-(braking/2)*duration**2
        v=max(0.,speed-braking*duration)
        pieces=[(0.,duration,0.,speed,-braking)] if duration>1e-10 else []
        if duration<dt:pieces.append((duration,dt,dx,0.,0.))
        assert dx<=cursor-x+1e-5,'Insufficient stopping distance'
        return dx,v,pieces
    bounds[0]=speed
    for i,(distance,_) in enumerate(remaining):
        bounds[i+1]=min(bounds[i+1],math.sqrt(bounds[i]**2+2*acceleration*distance))
    pieces=[];time=distance_done=0.;v=speed
    for i,(distance,cap) in enumerate(remaining):
        u,w=bounds[i:i+2]
        peak=min(cap,math.sqrt((2*acceleration*braking*distance+braking*u*u+acceleration*w*w)/(acceleration+braking)))
        peak=max(peak,u,w) # floating point roundoff only
        da=(peak*peak-u*u)/(2*acceleration);db=(peak*peak-w*w)/(2*braking)
        phases=[(max(0.,peak-u)/acceleration,acceleration,u),
                (max(0.,distance-da-db)/peak if peak else 0.,0.,peak),
                (max(0.,(peak-w)/braking),-braking,peak)]
        for duration,acc,initial in phases:
            duration=min(duration,dt-time)
            if duration>1e-10:
                pieces.append((time,time+duration,distance_done,initial,acc))
                distance_done+=initial*duration+.5*acc*duration*duration
                v=max(0.,initial+acc*duration);time+=duration
            if time>=dt-1e-10:return distance_done,v,pieces
    if time<dt:pieces.append((time,dt,distance_done,0.,0.));v=0.
    return distance_done,v,pieces

class ServiceMotion:
    def __init__(self,engine):
        self.e=engine;self.states={};self.fractions={};self.steps=0;self.speed_errors=0

    def start(self,vehicle,task,age,routes,phases,choice):
        self.states[vehicle]=dict(task=task,age=age,routes=routes,phases=phases,choice=choice,
            phase=0,route=routes[0],x=0.,speed=0.,ready=self.e.now,
            trace=None,trajectory=None,record=None,halted=False)

    def stop(self,vehicle,instant=False):
        self.states[vehicle]['halted']=True
        if instant:self.states[vehicle]['speed']=0.

    def advance(self,dt):
        for vehicle,s in self.states.items():
            if self.e.now<s['ready']-1e-8:continue
            blocked=getattr(self.e,'controlled_stops',None) and self.e.controlled_stops.blocked(vehicle)
            requested=self.fractions.get(vehicle,1.) if s['task'].label.startswith('service:') else 1.
            route=s['route'];fraction=0. if s['halted'] or blocked else requested
            acceleration,braking=self.e.kinematics(vehicle)
            dx,v,pieces=advance_route(route.segments,s['x'],s['speed'],fraction,dt,acceleration,braking)
            if getattr(self.e,'disruptions',None):self.e.disruptions.travel(vehicle,dx)
            self.steps+=1
            # Check physical limits at every analytical motion boundary as well
            # as step endpoints, independent of the requested fraction.
            for a,b,offset,u,acc in pieces:
                for t in [a,b]:
                    pos=s['x']+offset+u*(t-a)+.5*acc*(t-a)**2
                    velocity=max(0.,u+acc*(t-a));cursor=0.
                    for segment in route.segments:
                        if cursor-1e-7<=pos<=cursor+segment['length_m']+1e-7:
                            if velocity>segment['speed_cap_m_s']+1e-5:self.speed_errors+=1
                        cursor+=segment['length_m']
            assert self.speed_errors==0,'Terminal physical speed limit exceeded'
            if s['record'] is None and dx>1e-8:
                s['record']=dict(vehicle_id=vehicle,label=s['task'].label,start_s=self.e.now,
                    motion_start_s=self.e.now,end_s=None,choice=s['choice'])
                self.e.moves.append(s['record'])
                self.e.waits.append(dict(vehicle_id=vehicle,label=s['task'].label,
                    requested_s=s['age'],granted_s=self.e.now,wait_s=self.e.now-s['age']))
            if s['trace'] is None:
                s['trace']=Trace();s['trajectory']=[vehicle,self.e.now,self.e.now,route,s['trace']]
                self.e.trajectories.append(s['trajectory'])
            s['trace'].append(pieces,dx,v);s['trajectory'][2]=self.e.now+dt
            s['x']+=dx;s['speed']=v

    def finish_step(self):
        done=[];e=self.e
        for vehicle,s in self.states.items():
            route=s['route'];e.positions[vehicle]=route.point_at(s['x'])
            future=set().union(*(r.resources for r in s['routes'][s['phase']+1:]))
            e.p.release_except(vehicle,route.remaining(s['x'])|future)
            if route.distance-s['x']>1e-6 or s['speed']>1e-6 or s['halted']:continue
            if getattr(e,'controlled_stops',None) and e.controlled_stops.blocked(vehicle):continue
            if s['phase']+1<len(s['routes']):
                s['phase']+=1;s['route']=s['routes'][s['phase']];s['x']=s['speed']=0.
                s['ready']=e.now+s['phases'][s['phase']].get('pause_before_s',0)
                if s['ready']>e.now:e.event(s['ready'],2,'wake',vehicle,None)
                s['trace']=s['trajectory']=None
            else:
                e.p.park(vehicle,*route.end);s['record']['end_s']=e.now
                done.append((vehicle,s['record']))
        for vehicle,record in done:
            del self.states[vehicle];e.next(vehicle,record)
