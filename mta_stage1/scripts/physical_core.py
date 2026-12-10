"""Conservative exclusive-track simulator with continuous analytical motion.

Open-mainline motion uses rolling braking envelopes when enabled. Junction
movements reserve a clear exit. This is research protection, not actual CBTC.
"""
from dataclasses import dataclass
from collections import defaultdict
import heapq, math,copy,bisect

class Motion:
    def __init__(self,segments,acceleration=1.,braking=1.1):
        speeds=[0.]+[min(a['speed_cap_m_s'],b['speed_cap_m_s']) for a,b in zip(segments,segments[1:])]+[0.]
        for i,s in enumerate(segments):speeds[i+1]=min(speeds[i+1],math.sqrt(speeds[i]**2+2*acceleration*s['length_m']))
        for i in range(len(segments)-1,-1,-1):speeds[i]=min(speeds[i],math.sqrt(speeds[i+1]**2+2*braking*segments[i]['length_m']))
        self.pieces=[];t=x=0.
        for i,s in enumerate(segments):
            u,v=speeds[i:i+2];d=s['length_m']
            peak=min(s['speed_cap_m_s'],math.sqrt((2*acceleration*braking*d+braking*u*u+acceleration*v*v)/(acceleration+braking)))
            da=(peak*peak-u*u)/(2*acceleration);db=(peak*peak-v*v)/(2*braking)
            for dt,a,initial in [((peak-u)/acceleration,acceleration,u),(max(0,d-da-db)/peak,0,peak),((peak-v)/braking,-braking,peak)]:
                if dt>1e-10:self.pieces.append((t,t+dt,x,initial,a));x+=initial*dt+.5*a*dt*dt;t+=dt
        self.duration=t;self.distance=sum(s['length_m'] for s in segments)
    def at(self,t):
        if t>=self.duration-1e-9:return self.distance,0.
        if t<=0:return 0.,0.
        for a,b,x,v,acc in self.pieces:
            if t<=b:
                dt=t-a;return x+v*dt+.5*acc*dt*dt,max(0,v+acc*dt)
        raise AssertionError(t)
    def time_at(self,distance):
        if distance<=0:return 0.
        if distance>=self.distance:return self.duration
        lo,hi=0.,self.duration
        for _ in range(45):
            mid=(lo+hi)/2
            if self.at(mid)[0]<distance:lo=mid
            else:hi=mid
        return hi

class Protection:
    def __init__(self,lengths,groups,length=150,margin=25,cell=25,vehicle_lengths=None,cell_boundaries=None,path_local_margin=False):
        self.lengths=lengths;self.groups=groups;self.length=length;self.margin=margin;self.cell=cell
        self.path_local_margin=path_local_margin
        self.groups_by_part=defaultdict(list)
        for name,g in groups.items():
            for part in set(g['parts'])|set(g['mainline_intervals_m']):self.groups_by_part[part].append((name,g))
        self._indexed_groups=groups
        self.cell_boundaries={p:list(cuts) for p,cuts in (cell_boundaries or {}).items()}
        for p,cuts in self.cell_boundaries.items():
            if (p not in lengths or len(cuts)<2 or any(not math.isfinite(x) for x in cuts) or
                    cuts[0]!=0 or abs(cuts[-1]-lengths[p])>1e-6 or any(a>=b for a,b in zip(cuts,cuts[1:]))):
                raise ValueError('Invalid protection cell boundaries')
        self.vehicle_lengths=None if vehicle_lengths is None else dict(vehicle_lengths)
        if self.vehicle_lengths is not None and (not self.vehicle_lengths or any(not math.isfinite(x) or x<=0 for x in self.vehicle_lengths.values())):
            raise ValueError('Positive vehicle lengths required')
        self.owner={};self.held=defaultdict(set);self.opened={};self.intervals=[];self.now=0.
    def length_for(self,vehicle):
        if self.vehicle_lengths is None:return self.length
        if vehicle not in self.vehicle_lengths:raise ValueError(f'Missing vehicle length: {vehicle}')
        return self.vehicle_lengths[vehicle]
    def cell_for(self,part):return min(5,self.cell) if part.startswith('BMT-AY-') else self.cell
    def cell_bounds(self,part,index):
        if part in self.cell_boundaries:return self.cell_boundaries[part][index:index+2]
        cell=self.cell_for(part);return index*cell,(index+1)*cell
    def margin_for(self,part):return min(10,self.margin) if part.startswith('BMT-AY-') else self.margin
    def interval_resources(self,part,lo,hi,margin=True):
        result=set();pad=self.margin_for(part)/2 if margin else 0;cell=self.cell_for(part)
        lo_cell=max(0,lo-pad);hi_cell=min(self.lengths[part],hi+pad)
        if part in self.cell_boundaries:
            cuts=self.cell_boundaries[part]
            first=min(len(cuts)-2,max(0,bisect.bisect_right(cuts,lo_cell+1e-8)-1))
            last=max(first,min(len(cuts)-2,bisect.bisect_left(cuts,hi_cell-1e-8)-1))
        else:first,last=int(lo_cell//cell),int(max(lo_cell,hi_cell-1e-8)//cell)
        for i in range(first,last+1):result.add(('cell',part,i))
        if self._indexed_groups is not self.groups:
            self.groups_by_part=defaultdict(list)
            for name,g in self.groups.items():
                for key in set(g['parts'])|set(g['mainline_intervals_m']):self.groups_by_part[key].append((name,g))
            self._indexed_groups=self.groups
        for name,g in self.groups_by_part.get(part,()):
            if part in g['parts'] or (part in g['mainline_intervals_m'] and lo<g['mainline_intervals_m'][part][1]-1e-8 and hi>g['mainline_intervals_m'][part][0]+1e-8):
                if g.get('separate_parallel_tracks'):
                    # Straight movements lock their own track. Any connector
                    # locks its connected/crossed tracks (all tracks if unspecified).
                    lanes=g.get('connector_lanes',{}).get(part,g['mainline_intervals_m']) if part in g['parts'] else [part]
                    result.update(('switch',name,lane) for lane in lanes)
                else:result.add(('switch',name))
        return result
    def parked(self,part,centre,vehicle=None):
        h=self.length_for(vehicle)/2
        assert centre-h>=-1e-6 and centre+h<=self.lengths[part]+1e-6,(part,centre)
        cache=self.__dict__.get('_parked_cache')
        if cache is None or self._indexed_groups is not self.groups:
            cache={};self._parked_cache=cache
        key=(part,centre,h)
        res=cache.get(key)
        if res is None:
            res=frozenset(self.interval_resources(part,centre-h,centre+h))
            if len(cache)<65536:
                cache[key]=res
        return res
    def can_acquire(self,vehicle,resources):
        owner=self.owner
        for r in resources:
            o=owner.get(r)
            if o is not None and o!=vehicle:return False
        return True
    def acquire(self,vehicle,resources):
        owner=self.owner;opened=self.opened;held=self.held[vehicle];now=self.now
        for r in resources:
            o=owner.get(r)
            if o is None:
                opened[r]=(now,vehicle);owner[r]=vehicle;held.add(r)
            elif o!=vehicle:
                raise AssertionError((vehicle,[(x,owner[x]) for x in resources if x in owner and owner[x]!=vehicle][:3]))
    def release_except(self,vehicle,keep):
        held=self.held[vehicle]
        keep_set=keep if isinstance(keep,(set,frozenset)) else set(keep)
        if len(held)==len(keep_set) and held==keep_set:return
        owner=self.owner;opened=self.opened;intervals=self.intervals;now=self.now
        for r in held-keep_set:
            start,v=opened.pop(r);intervals.append((r,start,now,v));del owner[r]
        held.intersection_update(keep_set)
    def park(self,vehicle,part,centre):
        keep=self.parked(part,centre,vehicle);self.acquire(vehicle,keep);self.release_except(vehicle,keep)
    def remove(self,vehicle):self.release_except(vehicle,set())

class Route:
    def __init__(self,segments,protection,vehicle=None):
        self.segments=segments;self.p=protection;self.spans={};self.distance=sum(s['length_m'] for s in segments)
        self.vehicle=vehicle;self.length=protection.length_for(vehicle)
        local=(protection.path_local_margin is True or
               bool(protection.path_local_margin) and vehicle in protection.path_local_margin)
        self.start=(segments[0]['part_id'],segments[0]['from_m']);self.end=(segments[-1]['part_id'],segments[-1]['to_m'])
        cursor=0.;h=self.length/2
        for j,s in enumerate(segments):
            part=s['part_id'];a=s['from_m'];b=s['to_m'];direction=1 if b>a else -1
            lo,hi=sorted((a,b))
            # Extend the selected route at both stopping positions for the body.
            if j==0:
                tail=a-direction*(h+(protection.margin_for(part)/2 if local else 0));lo=min(lo,tail);hi=max(hi,tail)
            if j==len(segments)-1:
                front=b+direction*(h+(protection.margin_for(part)/2 if local else 0));lo=min(lo,front);hi=max(hi,front)
            lo=max(0,lo);hi=min(protection.lengths[part],hi)
            resources=protection.interval_resources(part,lo,hi,margin=not local)
            for r in resources:
                if r[0]=='cell':
                    rl,rh=protection.cell_bounds(part,r[2]);pad=h+protection.margin_for(part)/2
                    if local:rl=max(rl,lo);rh=min(rh,hi)
                else:
                    g=protection.groups[r[1]];rl,rh=g['mainline_intervals_m'].get(part,(0,protection.lengths[part]));pad=h
                    # A route can leave this track before the junction's full
                    # coordinate interval ends. Project only the portion used
                    # by this route, then include rear clearance. Otherwise an
                    # unused continuation can hold the switch through a later
                    # yard reversal even after the whole train has cleared it.
                    rl=max(rl,lo);rh=min(rh,hi)
                x,y=sorted((cursor+direction*(rl-a),cursor+direction*(rh-a)))
                enter,leave=x-pad,y+pad
                prev=self.spans.get(r,(enter,leave));self.spans[r]=(min(prev[0],enter),max(prev[1],leave))
            cursor+=s['length_m']
        self.resources=set(self.spans)|protection.parked(*self.start,vehicle=vehicle)|protection.parked(*self.end,vehicle=vehicle)
    def remaining(self,distance):return {r for r,(_,end) in self.spans.items() if end>=distance-1e-7}|self.p.parked(*self.end,vehicle=self.vehicle)
    def point_at(self,distance):
        cursor=0
        for s in self.segments:
            if distance<=cursor+s['length_m']+1e-8:
                return s['part_id'],s['from_m']+(1 if s['to_m']>s['from_m'] else -1)*max(0,min(s['length_m'],distance-cursor))
            cursor+=s['length_m']
        return self.end
    def body_resources(self,distance):
        # Independently intersect the train body with each selected track piece.
        cursor=0.;h=self.length/2;result=set()
        for i,s in enumerate(self.segments):
            a=cursor-h if i==0 else cursor
            b=cursor+s['length_m']+(h if i==len(self.segments)-1 else 0)
            lo=max(a,distance-h);hi=min(b,distance+h)
            if hi-lo>1e-7:
                direction=1 if s['to_m']>s['from_m'] else -1
                x=s['from_m']+direction*(lo-cursor);y=s['from_m']+direction*(hi-cursor)
                result.update(self.p.interval_resources(s['part_id'],min(x,y),max(x,y),margin=False))
            cursor+=s['length_m']
        return result

@dataclass
class Task:
    label:str
    alternatives:list
    earliest:float
    target:float|None=None
    allow_terminal_storage_fallback:bool=False
    preferred_choice:int|None=None
    preferred_wait_s:float=0.
    pace_to_target:bool=True

class Engine:
    def __init__(self,protection,start,rolling_parts=None,step_s=1.,vehicle_kinematics=None):
        self.p=protection;self.now=start;self.p.now=start;self.positions={};self.programs={};self.pending={};self.events=[];self.serial=0
        self.vehicle_kinematics=copy.deepcopy(vehicle_kinematics)
        if vehicle_kinematics is not None:
            for values in vehicle_kinematics.values():
                if any(not math.isfinite(values[k]) or values[k]<=0 for k in ('acceleration','braking')):raise ValueError('Invalid vehicle kinematics')
        self.moves=[];self.trajectories=[];self.completed=set();self.waits=[];self.cursor='';self.motion_checks=0;self.pending_routes={};self.initial_positions={}
        self.blocked_details=[];self.logged_blocks=set();self.started=False
        self.coordinator=None
        self.background_vehicles=set()
        self.boundary_manager=None
        self.service_motion=None # Opt-in online terminal control; legacy default unchanged.
        self.pending_durations={}
        self.preferred_wait_until={}
        from rolling_motion import Rolling
        self.rolling=Rolling(self,rolling_parts) if rolling_parts else None
        assert 0<step_s<=1
        self.step_s=step_s
    def kinematics(self,vehicle):
        if self.vehicle_kinematics is None:return 1.,1.1
        if vehicle not in self.vehicle_kinematics:raise ValueError(f'Missing vehicle kinematics: {vehicle}')
        values=self.vehicle_kinematics[vehicle]
        return values['acceleration'],values['braking']
    def motion_for(self,vehicle,segments):
        acceleration,braking=self.kinematics(vehicle)
        return Motion(segments,acceleration=acceleration,braking=braking)
    def event(self,time,priority,kind,vehicle,payload):
        self.serial+=1;heapq.heappush(self.events,(time,priority,vehicle,self.serial,kind,payload))
    def add(self,vehicle,program,part,centre):
        assert not self.started,'The fleet is fixed before simulation starts'
        assert vehicle not in self.programs,'A physical vehicle may be created only once at initialization'
        self.kinematics(vehicle)
        if getattr(self,'serializable_programs',False):
            from task_continuation import Continuation
            program=Continuation.from_generator(program)
        self.initial_positions[vehicle]=(part,centre)
        self.p.park(vehicle,part,centre);self.positions[vehicle]=(part,centre);self.programs[vehicle]=program;self.next(vehicle,None)
    def enter_background(self,vehicle,program,part,centre):
        """Admit a fixed prescribed background trip at an external boundary."""
        assert vehicle not in self.programs,'A background vehicle may enter only once'
        self.kinematics(vehicle)
        needed=self.p.parked(part,centre,vehicle=vehicle)
        if not self.p.can_acquire(vehicle,needed):
            return False
        if getattr(self,'serializable_programs',False):
            from task_continuation import Continuation
            program=Continuation.from_generator(program)
        self.background_vehicles.add(vehicle)
        self.initial_positions[vehicle]=(part,centre)
        self.p.park(vehicle,part,centre);self.positions[vehicle]=(part,centre);self.programs[vehicle]=program;self.next(vehicle,None)
        return True
    def exit_background(self,vehicle):
        """Release resources cleanly after a background train clears the exit boundary."""
        assert vehicle in self.background_vehicles
        self.p.release_except(vehicle,set())
        self.positions.pop(vehicle,None)
        self.pending.pop(vehicle,None)
        self.pending_routes.pop(vehicle,None)
        self.pending_durations.pop(vehicle,None)
        self.preferred_wait_until.pop(vehicle,None)
        self.completed.add(vehicle)
    def next(self,vehicle,value):
        try:task=self.programs[vehicle].send(value)
        except StopIteration:
            if vehicle in self.background_vehicles:
                self.exit_background(vehicle)
            else:
                self.completed.add(vehicle)
            return
        assert task.alternatives
        task=copy.deepcopy(task)
        preparation=max(phases[0].get('pause_before_s',0) for phases in task.alternatives)
        task.earliest=max(task.earliest,self.now+preparation)
        for phases in task.alternatives:phases[0]['pause_before_s']=0
        assert task.preferred_wait_s>=0
        self.pending[vehicle]=(task,max(self.now,task.earliest))
        self.preferred_wait_until.pop(vehicle,None)
        self.pending_routes[vehicle]=[[Route(p['segments'],self.p,vehicle) for p in phases] for phases in task.alternatives]
        if task.target is not None and len(task.alternatives)>1:
            self.pending_durations[vehicle]=[sum(self.motion_for(vehicle,p['segments']).duration+p.get('pause_before_s',0)
                for p in phases) for phases in task.alternatives]
        if task.earliest>self.now:self.event(task.earliest,2,'wake',vehicle,None)
        if task.preferred_choice is not None and task.preferred_wait_s:
            assert 0<=task.preferred_choice<len(task.alternatives)
            self.event(max(self.now,task.earliest)+task.preferred_wait_s,2,'wake',vehicle,None)
    def can_wait_for_preferred_path(self,vehicle,task):
        needed=set().union(*(r.resources for r in self.pending_routes[vehicle][task.preferred_choice]))
        blocked={r:self.p.owner[r] for r in needed if self.p.owner.get(r,vehicle)!=vehicle}
        if not blocked:return False
        for owner in set(blocked.values()):
            if owner in self.pending:
                departing,_=self.pending[owner];choices=self.pending_routes[owner]
                if not (departing.earliest<=self.now+1e-8 and departing.label.startswith('service:')
                        and departing.label.endswith(':0') and len(choices)==1 and len(choices[0])==1):return False
                if not self.p.can_acquire(owner,choices[0][0].resources):return False
                if self.coordinator and not self.coordinator.permits(owner,departing,choices[0]):return False
            else:
                # Only already committed releases count as evidence that a
                # moving train will clear soon. Never guess a future departure.
                for resource,b in blocked.items():
                    if b!=owner:continue
                    releases=[t for t,_,v,_,kind,payload in self.events
                        if v==owner and kind=='release' and payload==resource]
                    if not releases or min(releases)>self.now+60:return False
        return True
    def dispatch(self,speed_requests=None,service_actions=None):
        if self.boundary_manager is not None:
            self.boundary_manager.try_admit()
        order=sorted(self.pending,key=lambda v:(self.pending[v][1],v<=self.cursor,v))
        coord=self.coordinator
        has_dtick=coord is not None and hasattr(coord,'begin_dispatch_tick')
        if has_dtick:coord.begin_dispatch_tick()
        try:
            self._dispatch_loop(order,speed_requests,service_actions,coord if has_dtick else None)
        finally:
            if has_dtick:coord.end_dispatch_tick()
    def _dispatch_loop(self,order,speed_requests,service_actions,dtick_coord):
        for v in order:
            task,age=self.pending[v]
            if getattr(self,'controlled_stops',None) and self.controlled_stops.blocked(v):continue
            if service_actions is not None and task.label.startswith('service:') and v not in service_actions:continue
            if task.earliest>self.now+1e-8:continue
            if task.preferred_choice is not None and v not in self.preferred_wait_until:
                self.preferred_wait_until[v]=(age+task.preferred_wait_s
                    if task.preferred_wait_s and self.can_wait_for_preferred_path(v,task) else self.now)
            if self.now-age>1800 and (v,task.label) not in self.logged_blocks and len(self.blocked_details)<100:
                blockers={self.p.owner[r] for routes in self.pending_routes[v] for route in routes for r in route.resources if r in self.p.owner and self.p.owner[r]!=v}
                self.blocked_details.append(dict(time=self.now,vehicle=v,label=task.label,age=age,blockers={b:dict(position=self.positions[b],pending_label=self.pending[b][0].label if b in self.pending else 'moving_or_finished',earliest=self.pending[b][0].earliest if b in self.pending else None) for b in blockers}))
                self.logged_blocks.add((v,task.label))
            choices=range(len(task.alternatives))
            if task.target is not None and len(task.alternatives)>1:
                # Prefer an available path that can meet the arrival time.
                # Preserve the original order when both can do so. This uses
                # only present time and prescribed speeds, not future traffic.
                choices=sorted(choices,key=lambda i:(task.preferred_choice is not None and i!=task.preferred_choice,
                    max(0.,self.now+self.pending_durations[v][i]-task.target),i))
            for choice in choices:
                if (task.preferred_choice is not None and choice!=task.preferred_choice
                        and self.now<self.preferred_wait_until[v]-1e-8):continue
                phases=task.alternatives[choice]
                routes=self.pending_routes[v][choice]
                if getattr(self,'disruptions',None) and self.disruptions.route_blocked(routes):continue
                assert routes[0].start[0]==self.positions[v][0] and abs(routes[0].start[1]-self.positions[v][1])<1e-5,(v,task.label,routes[0].start,self.positions[v])
                for a,b in zip(routes,routes[1:]):assert a.end[0]==b.start[0] and abs(a.end[1]-b.start[1])<1e-5
                if self.coordinator and not self.coordinator.permits(v,task,routes):continue
                if self.rolling and self.rolling.eligible(task,phases,routes[0]):
                    kwargs={'choice':choice} if choice else {}
                    if speed_requests is not None and v in speed_requests:
                        self.rolling.start(v,task,age,routes[0],speed_fraction=speed_requests[v][choice],**kwargs)
                    else:self.rolling.start(v,task,age,routes[0],**kwargs)
                    del self.pending[v];self.cursor=v
                    if dtick_coord is not None:dtick_coord.note_dispatch_start(v,routes[0])
                    break
                needed=set().union(*(r.resources for r in routes))
                if not self.p.can_acquire(v,needed):continue
                self.p.acquire(v,needed);del self.pending[v];self.cursor=v
                if self.coordinator:self.coordinator.started(v,task)
                if self.service_motion is not None and (task.label.startswith('service:') or
                        (getattr(self,'disruptions',None) and self.disruptions.interruptible_empty)):
                    self.service_motion.start(v,task,age,routes,phases,choice)
                    break
                self.waits.append(dict(vehicle_id=v,label=task.label,requested_s=age,granted_s=self.now,wait_s=self.now-age))
                time=self.now;first_motion=None
                for i,(phase,route) in enumerate(zip(phases,routes)):
                    time+=phase.get('pause_before_s',0)
                    if first_motion is None:first_motion=time
                    fraction=1.
                    if speed_requests is not None and v in speed_requests:
                        fraction=speed_requests[v][choice]
                    elif task.pace_to_target and task.target is not None and len(phases)==1:
                        for f in [.25,.5,.75,1.]:
                            trial=self.motion_for(v,[dict(s,speed_cap_m_s=s['speed_cap_m_s']*f) for s in route.segments])
                            if time+trial.duration<=task.target+1e-8:fraction=f;break
                    motion=self.motion_for(v,[dict(s,speed_cap_m_s=s['speed_cap_m_s']*fraction) for s in route.segments])
                    self.trajectories.append((v,time,time+motion.duration,route,motion))
                    future=set().union(*(r.resources for r in routes[i+1:]))|self.p.parked(*routes[-1].end,vehicle=v)
                    for resource,(_,leave) in route.spans.items():
                        if resource not in future and 0<leave<route.distance-1e-6:
                            self.event(time+motion.time_at(leave)+1e-7,0,'release',v,resource)
                    time+=motion.duration
                record=dict(vehicle_id=v,label=task.label,start_s=self.now,motion_start_s=first_motion,end_s=time,choice=choice)
                self.moves.append(record)
                self.event(time,1,'finish',v,(routes[-1].end,record))
                break
            else:
                if task.allow_terminal_storage_fallback:
                    # Storage may fill while this final parking request waits.
                    # Stay at the existing terminal berth only when every yard
                    # destination is occupied by a train whose program is done.
                    owners=[{self.p.owner[r] for r in self.p.parked(*routes[-1].end,vehicle=v)
                             if r in self.p.owner and self.p.owner[r]!=v}
                            for routes in self.pending_routes[v]]
                    if owners and all(o and o<=self.completed for o in owners):
                        del self.pending[v]
                        self.next(v,None)
    def advance_once(self,until):
        """Advance one native event/motion interval, without dispatching new moves."""
        assert until>=self.now
        self.started=True
        if self.now>=until:return
        time=min(until,self.events[0][0] if self.events else until)
        if self.boundary_manager is not None:
            time=min(time,self.boundary_manager.next_time(until))
        active=self.rolling and self.rolling.states
        service_active=self.service_motion and self.service_motion.states
        if active or service_active:time=min(time,self.now+self.step_s)
        if active and hasattr(self.rolling,'completion_interval'):
            time=min(time,self.now+self.rolling.completion_interval(time-self.now))
        updates=self.rolling.advance(time-self.now) if active and time>self.now else []
        if service_active and time>self.now:self.service_motion.advance(time-self.now)
        self.now=time;self.p.now=time
        if getattr(self,'disruptions',None):self.disruptions.flush()
        if updates:self.rolling.finish_step(updates)
        if service_active:self.service_motion.finish_step()
        batch=[]
        while self.events and self.events[0][0]<=time+1e-8:batch.append(heapq.heappop(self.events))
        for _,_,v,_,kind,payload in batch:
            if kind=='controlled_stop':self.controlled_stops.handle(*payload)
            elif kind=='entry_closure':self.disruptions.gate_event(*payload)
            elif kind=='release':self.p.release_except(v,self.p.held[v]-{payload})
            elif kind=='finish':
                endpoint,record=payload;self.positions[v]=endpoint;self.p.park(v,*endpoint);self.next(v,record)
            elif kind=='emergency_stop':
                if self.service_motion and v in self.service_motion.states:
                    self.service_motion.stop(v,**payload)
                else:
                    assert self.rolling
                    self.rolling.stop(v,**payload)
    def run(self,until):
        assert until>=self.now
        self.started=True
        self.dispatch()
        while self.now<until:
            self.advance_once(until)
            self.dispatch()
        self.now=until;self.p.now=until
    def audit(self):
        grouped=defaultdict(list)
        for r,a,b,v in self.p.intervals:grouped[r].append((a,b,v))
        for r,(a,v) in self.p.opened.items():grouped[r].append((a,self.now,v))
        errors=[]
        for resource,rows in grouped.items():
            rows.sort()
            for a,b in zip(rows,rows[1:]):
                if a[1]>b[0]+1e-8 and a[2]!=b[2]:errors.append((resource,a,b))
        return dict(occupancy_errors=errors,reservation_intervals=sum(map(len,grouped.values())),vehicles=len(self.positions),finished_programs=len(self.completed))

    def position_at(self,vehicle,time):
        relevant=[r for r in self.trajectories if r[0]==vehicle and r[1]<=time]
        if not relevant:return self.initial_positions[vehicle]
        _,a,b,route,motion=relevant[-1]
        return route.point_at(motion.at(min(time-a,b-a))[0])

    def check_body_coverage(self,step=5):
        histories=defaultdict(list)
        for r,a,b,v in self.p.intervals:histories[r].append((a,b,v))
        for r,(a,v) in self.p.opened.items():histories[r].append((a,self.now,v))
        for rows in histories.values():rows.sort()
        starts={r:[x[0] for x in rows] for r,rows in histories.items()}
        errors=[];samples=0;speed_errors=[]
        for v,a,b,route,motion in self.trajectories:
            if a>self.now:continue
            duration=min(b,self.now)-a
            times={0.,duration}|{min(duration,i*step) for i in range(int(duration/step)+1)}
            # Include every acceleration/cruise/braking boundary as well.
            times|={t for piece in motion.pieces for t in piece[:2] if 0<=t<=duration}
            for dt in sorted(times):
                t=a+dt;x,speed=motion.at(dt);samples+=1
                for resource in route.body_resources(x):
                    rows=histories[resource];index=bisect.bisect_right(starts[resource],t+1e-7)-1
                    if index>0 and rows[index][2]!=v and rows[index-1][2]==v and rows[index-1][1]>=t-1e-6:
                        index-=1
                    if index<0 or rows[index][2]!=v or rows[index][1]<t-1e-6:
                        if len(errors)<10:errors.append((v,t,resource))
                if speed<0 or x<0 or x>route.distance+1e-6:speed_errors.append((v,t,x,speed))
        return dict(sample_step_s=step,body_samples=samples,unprotected_body_samples=errors,motion_bounds_errors=speed_errors)
