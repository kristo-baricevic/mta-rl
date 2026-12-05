"""Online mainline protection against a stationary obstacle at its current position.

Each step commits motion plus enough owned track to brake at 1.1 m/s².
No future motion of the train ahead is credited. Junction shunts remain atomic.
"""
import math,bisect

def prefix(speed,cap,distance,dt,braking=1.1,acceleration=1.):
    assert distance+1e-5>=speed*speed/(2*braking),(speed,distance)
    distance=max(distance,speed*speed/(2*braking))
    peak=min(max(cap,speed),math.sqrt((2*acceleration*braking*distance+braking*speed*speed)/(acceleration+braking)))
    peak=max(speed,peak)
    da=(peak*peak-speed*speed)/(2*acceleration);db=peak*peak/(2*braking)
    phases=[((peak-speed)/acceleration,acceleration,speed),
            (max(0,distance-da-db)/peak if peak else 0,0.,peak),
            (peak/braking,-braking,peak)]
    pieces=[];t=x=0.;v=speed
    for duration,a,u in phases:
        duration=min(duration,dt-t)
        if duration>1e-10:
            pieces.append((t,t+duration,x,u,a))
            x+=u*duration+.5*a*duration*duration
            v=max(0,u+a*duration);t+=duration
        if t>=dt-1e-10:break
    if t<dt-1e-10:pieces.append((t,dt,x,0.,0.));v=0.
    return x,v,pieces

def controlled_prefix(speed,cap,distance,dt,braking=1.1,acceleration=1.):
    """Lower a requested speed with physical braking, never an instant jump."""
    if speed<=cap:return prefix(speed,cap,distance,dt,braking,acceleration)
    duration=min(dt,(speed-cap)/braking)
    dx=speed*duration-(braking/2)*duration*duration
    velocity=max(cap,speed-braking*duration)
    pieces=[(0.,duration,0.,speed,-braking)]
    if duration<dt:
        rest,v,tail=prefix(velocity,cap,max(0.,distance-dx),dt-duration,braking,acceleration)
        pieces.extend((a+duration,b+duration,x+dx,u,acc) for a,b,x,u,acc in tail)
        return dx+rest,v,pieces
    return dx,velocity,pieces

class Trace:
    def __init__(self):
        self.pieces=[];self.starts=[];self.duration=0.;self.distance=0.;self.speed=0.
    def append(self,pieces,dx,speed):
        for a,b,x,v,acc in pieces:
            row=(a+self.duration,b+self.duration,x+self.distance,v,acc)
            if self.pieces:
                old=self.pieces[-1];endv=old[3]+old[4]*(old[1]-old[0])
                if abs(old[1]-row[0])<1e-7 and abs(old[4]-acc)<1e-10 and abs(endv-v)<1e-7:
                    self.pieces[-1]=(old[0],row[1],old[2],old[3],old[4]);continue
            self.starts.append(row[0]);self.pieces.append(row)
        self.duration+=pieces[-1][1] if pieces else 0
        self.distance+=dx;self.speed=speed
    def at(self,t):
        if t>=self.duration:return self.distance,self.speed
        if t<=0:return 0.,self.pieces[0][3] if self.pieces else 0.
        a,b,x,v,acc=self.pieces[max(0,bisect.bisect_right(self.starts,t)-1)]
        dt=t-a
        return x+v*dt+.5*acc*dt*dt,max(0.,v+acc*dt)

class Rolling:
    def __init__(self,engine,parts):
        self.e=engine;self.parts=set(parts);self.states={}
        self.checks=0;self.minimum_slack=math.inf;self.blocked_seconds=0.;self.emergency_events=[]
    def eligible(self,task,phases,route):
        return (len(task.alternatives)==1 and len(phases)==1 and
                len(phases[0]['segments'])==1 and phases[0]['segments'][0]['part_id'] in self.parts
                and not any(r[0]=='switch' for r in route.resources))
    def start(self,v,task,age,route,speed_fraction=None):
        from physical_core import Motion
        cap=route.segments[0]['speed_cap_m_s']
        if speed_fraction is not None:cap*=speed_fraction
        elif task.pace_to_target and task.target is not None:
            for f in [.25,.5,.75,1.]:
                if self.e.now+self.e.motion_for(v,[dict(route.segments[0],speed_cap_m_s=cap*f)]).duration<=task.target+1e-8:
                    cap*=f;break
        self.states[v]=dict(task=task,age=age,route=route,x=0.,speed=0.,cap=cap,
                            halted=False,trace=None,record=None,trajectory=None)
    def stop(self,v,instant=False):
        s=self.states[v];s['halted']=True
        self.emergency_events.append(dict(vehicle=v,time=self.e.now,instant=instant,speed_before=s['speed']))
        if instant:s['speed']=0.
    def advance(self,dt):
        e=self.e;p=e.p;updates=[]
        # All physical positions remain at the common start-of-step state.
        # Reservations may only add protection until every proposal is ready.
        for v,s in sorted(self.states.items()):
            route=s['route'];x=s['x'];speed=s['speed']
            acceleration,braking=e.kinematics(v)
            limit=route.distance
            for resource,(enter,leave) in route.spans.items():
                if leave>x-1e-7 and p.owner.get(resource,v)!=v:
                    limit=min(limit,enter-1e-5)
            slack=limit-x-speed*speed/(2*braking)
            self.checks+=1;self.minimum_slack=min(self.minimum_slack,slack)
            assert slack>=-1e-4,(v,x,speed,limit,slack)
            if s['halted'] or (getattr(e,'controlled_stops',None) and e.controlled_stops.blocked(v)):
                duration=min(dt,speed/braking);dx=speed*duration-(braking/2)*duration*duration
                velocity=max(0.,speed-braking*duration)
                pieces=[(0.,duration,0.,speed,-braking)] if duration>1e-10 else []
                if duration<dt:pieces.append((duration,dt,dx,0.,0.))
            else:
                motion=controlled_prefix if s.get('dynamic_cap',False) else prefix
                dx,velocity,pieces=motion(speed,s['cap'],max(0.,limit-x),dt,braking,acceleration)
            newx=x+dx;stopx=newx+velocity*velocity/(2*braking)
            if getattr(e,'disruptions',None):e.disruptions.travel(v,dx)
            assert stopx<=limit+1e-4,(v,stopx,limit)
            part,a=route.point_at(x);_,b=route.point_at(min(route.distance,stopx))
            h=route.length/2
            resources=p.interval_resources(part,min(a,b)-h,max(a,b)+h)
            p.acquire(v,resources)
            if dx<1e-7:self.blocked_seconds+=dt
            if s['trace'] is None and dx>1e-8:
                s['trace']=Trace()
                s['record']=dict(vehicle_id=v,label=s['task'].label,start_s=e.now,motion_start_s=e.now,end_s=None,choice=0)
                e.moves.append(s['record'])
                e.waits.append(dict(vehicle_id=v,label=s['task'].label,requested_s=s['age'],granted_s=e.now,wait_s=e.now-s['age']))
                s['trajectory']=[v,e.now,e.now,route,s['trace']]
                e.trajectories.append(s['trajectory'])
            if s['trace'] is not None:
                s['trace'].append(pieces,dx,velocity);s['trajectory'][2]=e.now+dt
            updates.append((v,newx,velocity))
        return updates
    def finish_step(self,updates):
        e=self.e;p=e.p;done=[]
        for v,x,speed in updates:
            s=self.states[v];route=s['route'];s['x']=x;s['speed']=speed
            _,braking=e.kinematics(v)
            part,centre=route.point_at(x);e.positions[v]=(part,centre)
            _,stop=route.point_at(min(route.distance,x+speed*speed/(2*braking)));h=route.length/2
            keep=p.interval_resources(part,min(centre,stop)-h,max(centre,stop)+h)
            p.release_except(v,keep)
            if (route.distance-x<1e-6 and speed<1e-6 and not s['halted']
                    and not (getattr(e,'controlled_stops',None) and e.controlled_stops.blocked(v))):
                e.positions[v]=route.end;p.park(v,*route.end)
                s['record']['end_s']=e.now;done.append((v,s['record']))
        for v,record in done:del self.states[v];e.next(v,record)
    def report(self):
        return dict(stopping_envelope_checks=self.checks,
                    minimum_stopping_slack_m=None if math.isinf(self.minimum_slack) else self.minimum_slack,
                    rolling_stopped_seconds=self.blocked_seconds,emergency_events=self.emergency_events)
