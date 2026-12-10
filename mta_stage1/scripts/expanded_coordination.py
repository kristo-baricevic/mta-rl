"""Local terminal admission; long empty journeys keep normal spacing protection.

A train promises its destination only on its final approach, beginning at the
last known platform on the path. This prevents remote platform claims from
blocking the service needed to clear the empty train's route.
"""
from physical_core import Route
from types import SimpleNamespace
from expanded_rolling import junction_windows,junction_window_resources,end_berth_window,window


def directed_pieces(routes):
    return [(s['part_id'],min(s['from_m'],s['to_m'])-r.length/2,max(s['from_m'],s['to_m'])+r.length/2,
             1 if s['to_m']>s['from_m'] else -1) for r in routes for s in r.segments]


def opposing(a,b):
    by_part={}
    for p,x,y,d in b:by_part.setdefault(p,[]).append((x,y,d))
    return any(d!=e and min(hi,y)-max(lo,x)>1e-6
        for p,lo,hi,d in a for x,y,e in by_part.get(p,()))


def slice_segments(segments,start,end):
    result=[];cursor=0.
    for s in segments:
        a=max(start,cursor);b=min(end,cursor+s['length_m'])
        if b-a>1e-6:
            sign=1 if s['to_m']>s['from_m'] else -1
            result.append(dict(s,from_m=s['from_m']+sign*(a-cursor),
                to_m=s['from_m']+sign*(b-cursor),length_m=b-a))
        cursor+=s['length_m']
    return result


class ExpandedCoordinator:
    def __init__(self,engine,vehicles,legacy=None,platforms=None,directions=None,traffic_directions=None,reversal_spans=None,twoway_exit_platforms=None):
        self.e=engine;self.vehicles=set(vehicles);self.legacy=legacy
        self.platforms=platforms or {};self.claims={};self.deferrals={};self.last_denial={}
        self.maneuvers={};self.directions=directions or {};self.exit_claims={}
        self.reversal_spans=reversal_spans or {}
        self.twoway_exit_platforms=twoway_exit_platforms or {}
        self.admission_queue={};self.admission_serial=0
        self.inwood_exits = {}
        self.dyckman_approaches = {}
        self.dyckman_waited = set()
        self.corridor_entries = {}
        self.terminal_arrival_tasks = set()
        self.crossing_waiters = {}
        self.wait_since = {}
        self._tick_active = False
        self._tick_coord_res = {}
        self._tick_coord_sets = {}
        from expanded_direction import DirectionProtection
        self.direction_protection=DirectionProtection(engine,traffic_directions if traffic_directions is not None else self.directions)

    def _tick_index_coord_claim(self,other,routes):
        res=self.active_claim_resources(other,routes)
        self._tick_coord_sets[other]=res
        idx=self._tick_coord_res
        for r in res:
            bucket=idx.get(r)
            if bucket is None:idx[r]=[other]
            elif other not in bucket:bucket.append(other)

    def begin_advance_tick(self):
        self._tick_active=False
        self.cleanup()
        self.direction_protection.cleanup()
        self._tick_active=True
        self._tick_coord_res={}
        self._tick_coord_sets={}
        for other,(_,routes,_) in self.claims.items():
            self._tick_index_coord_claim(other,routes)
        self._tick_rolling_by_part=self._build_rolling_by_part()
        self.direction_protection._begin_tick()

    def end_advance_tick(self):
        self._tick_active=False
        self._tick_coord_res={}
        self._tick_coord_sets={}
        self._tick_rolling_by_part=None
        self.direction_protection._end_tick()

    def _build_rolling_by_part(self):
        rolling=getattr(self.e,'rolling',None)
        if not rolling:return {}
        by_part={}
        for other,state in rolling.states.items():
            route=state['route']
            parts=getattr(route,'_parts_set',None)
            if parts is None:
                parts=frozenset(s['part_id'] for s in route.segments)
                route._parts_set=parts
            for pt in parts:
                bucket=by_part.get(pt)
                if bucket is None:by_part[pt]=[other]
                else:bucket.append(other)
        return by_part

    def __getattr__(self,name):
        legacy=self.__dict__.get('legacy')
        if legacy is None:raise AttributeError(name)
        return getattr(legacy,name)

    def begin(self,vehicle,phases):
        self.maneuvers[vehicle]=dict(token=object(),index=0,
            routes=[Route(p['segments'],self.e.p,vehicle) if p['segments'] else None for p in phases])

    def phase(self,vehicle,index):
        movement=self.maneuvers[vehicle];previous=movement['index'];movement['index']=index
        claim=self.claims.get(vehicle)
        if claim:
            token,routes,last=claim
            if index>last:self.claims.pop(vehicle)
            else:
                consumed=sum(r is not None for r in movement['routes'][previous:index])
                self.claims[vehicle]=(token,routes[consumed:],last)

    def end(self,vehicle):
        self.claims.pop(vehicle,None);self.maneuvers.pop(vehicle,None)

    def token(self,vehicle,task):
        return self.maneuvers[vehicle]['token'] if vehicle in self.maneuvers else task

    def local_maneuver(self,vehicle,task,route):
        # Keep consecutive local reversals together. Never promise the far end
        # of a later mainline journey while still leaving the current yard.
        routes=[route];movement=self.maneuvers.get(vehicle)
        last=movement['index'] if movement else 0
        if self.dyckman_approaches.get(vehicle) == task.label and vehicle in self.dyckman_waited:
            # This admission ends at Dyckman. The final leg will request the
            # terminal and storage movement together on reaching the platform.
            return routes,last
        if route.end[0] in ('IND-D-6::part0','IND-D-8::part0') and route.start[0]=='IND-D-2::part0':
            # Allow Forest Hills-71 Av (G08) trains to clear IND-D-2 into the
            # dedicated lower-level IND-D-6/IND-D-8 relay tracks while the prior
            # train finishes departing IND-D-1.
            return routes,last
        if movement:
            for index in range(last+1,len(movement['routes'])):
                following=movement['routes'][index]
                if following is not None:
                    boundary,_,prefix=self.scope(following,SimpleNamespace(label='expanded_empty:lookahead'))
                    if boundary:
                        routes.append(prefix);last=index;break
                    routes.append(following)
                last=index
        return routes,last

    def scope(self,route,task):
        if not hasattr(route,'admission_scope'):
            positions=[];cursor=0.
            if task.label.startswith('expanded_empty:'):
                for s in route.segments:
                    part=s['part_id']
                    allowed=self.direction_protection.directions.get(part)
                    if allowed and len(allowed)>1:
                        cursor+=s['length_m'];continue
                    lo,hi=sorted((s['from_m'],s['to_m']))
                    spans=self.reversal_spans.get(part,())
                    exits=self.twoway_exit_platforms.get(part,())
                    for x in self.platforms.get(part,()):
                        if lo<=x<=hi:
                            d=cursor+abs(x-s['from_m'])
                            h=route.length/2
                            if route.length<d<route.distance-route.length and h<=x<=self.e.p.lengths[part]-h:
                                if not any(min(x+h,b)-max(x-h,a)>1e-6 for a,b in spans) and not any(abs(x-ex)<=h for ex in exits):
                                    positions.append(d)
                    cursor+=s['length_m']
            boundary=max(positions,default=0.)
            if task.label.startswith('expanded_empty:') and route.distance-boundary>2000:
                # Avoid locking a terminal reversal berth from >2 km away across
                # a long express track with no intermediate platform.
                cursor=0.;h=route.length/2
                for s in route.segments:
                    part=s['part_id'];sign=1 if s['to_m']>s['from_m'] else -1
                    allowed=self.direction_protection.directions.get(part)
                    if cursor+s['length_m']>boundary and allowed and sign in allowed and s['length_m']>(2500 if allowed=={sign} else 4000):
                        pad=h+self.e.p.margin_for(part)/2+1e-5
                        end_d=min(cursor+s['length_m']-pad,route.distance-route.length-1e-5)
                        b_pos=s['from_m']+sign*max(0.,boundary-cursor)
                        for ra,rb in self.reversal_spans.get(part,()):
                            if sign>0 and rb>b_pos-pad:
                                end_d=min(end_d,cursor+(ra-s['from_m'])-pad-self.e.p.cell)
                            elif sign<0 and ra<b_pos+pad:
                                end_d=min(end_d,cursor+(s['from_m']-rb)-pad-self.e.p.cell)
                        for enter,leave in junction_windows(route,boundary,end_d):
                            if enter<=end_d<=leave:
                                end_d=min(end_d,enter-1e-5)
                        if end_d>boundary+2000:
                            x_pos=s['from_m']+sign*(end_d-cursor)
                            if h<=x_pos<=self.e.p.lengths[part]-h:
                                boundary=end_d;positions.append(end_d)
                    cursor+=s['length_m']
            if boundary and len(positions)==1:
                # Never split a single-stage empty approach at a counterflow
                # platform (DirectionProtection has no intervening stretch and
                # local_maneuver must not hold a half-way wrong-way prefix).
                first_prefix=slice_segments(route.segments,0,boundary)
                if first_prefix:
                    last_seg=first_prefix[-1]
                    last_sign=1 if last_seg['to_m']>last_seg['from_m'] else -1
                    allowed=self.direction_protection.directions.get(last_seg['part_id'])
                    if allowed and last_sign not in allowed:
                        boundary=0.;positions=[]
            if task.label.startswith(('service:','background:')):
                first=route.segments[0];part=first['part_id']
                sign=1 if first['to_m']>first['from_m'] else -1
                # A prescribed one-direction approach can be used while the
                # berth clears. Stop with the full train before the first
                # junction (including unused crossovers) and before any
                # terminal reversal span; keep unknown or two-way approaches local.
                if self.directions.get(part)=={sign} and self.direction_protection.directions.get(part) in (None,{sign}):
                    distance=0.
                    for segment in route.segments:
                        if segment['part_id']!=part:
                            pad=route.length/2+self.e.p.margin_for(part)/2+1e-5
                            boundary=max(0.,distance-pad)
                            other_entries=[a for r,(a,_) in route.spans.items() if r[0]=='cell' and r[1]!=part]
                            if other_entries:
                                boundary=min(boundary,max(0.,min(other_entries)-1e-5))
                            for enter,leave in junction_windows(route,0,distance):
                                boundary=min(boundary,max(0.,enter-1e-5))
                            for ra,rb in self.reversal_spans.get(part,()):
                                if sign>0 and rb>first['from_m']-pad:
                                    boundary=min(boundary,max(0.,ra-first['from_m']-pad-self.e.p.cell))
                                elif sign<0 and ra<first['from_m']+pad:
                                    boundary=min(boundary,max(0.,first['from_m']-rb-pad-self.e.p.cell))
                            break
                        distance+=segment['length_m']
            tail=Route(slice_segments(route.segments,boundary,route.distance),self.e.p,route.vehicle) if boundary else route
            prefix=Route(slice_segments(route.segments,0,min(positions)),self.e.p,route.vehicle) if positions else route
            if boundary and task.label.startswith('expanded_empty:') and prefix.distance>2500.0:
                cursor=0.
                for s in prefix.segments:
                    sign=1 if s['to_m']>s['from_m'] else -1
                    allowed=self.direction_protection.directions.get(s['part_id'])
                    if allowed and sign in allowed and s['length_m']>(2500.0 if allowed=={sign} else 4000.0):
                        cut=min(prefix.distance,cursor+min(600.0,s['length_m']))
                        local_segs=slice_segments(prefix.segments,0.0,cut)
                        if local_segs:
                            prefix=Route(local_segs,self.e.p,route.vehicle)
                        break
                    cursor+=s['length_m']
            route.admission_scope=(boundary,tail,prefix)
        return route.admission_scope

    def exit_pieces(self,vehicle,route):
        state=self.e.rolling.states.get(vehicle)
        rear=max(0.,state['x']-route.length/2-self.e.p.margin/2) if state else 0.
        return [(s['part_id'],min(s['from_m'],s['to_m'])-route.length/2,max(s['from_m'],s['to_m'])+route.length/2,
                 1 if s['to_m']>s['from_m'] else -1)
                for s in slice_segments(route.segments,rear,route.distance)]

    def _claim_rear(self,other,route):
        state=self.e.rolling.states.get(other) if getattr(self.e,'rolling',None) else None
        if not state:
            return 0.
        active=state['route']
        if route.end==active.end and route.distance<=active.distance+1e-6:
            offset=active.distance-route.distance
        elif route.start==active.start and route.distance<=active.distance+1e-6:
            offset=0.
        else:
            return 0.
        return max(0.,state['x']-offset-route.length/2-self.e.p.margin/2)

    def claim_pieces(self,other,routes):
        """Directed pieces for a coordinator claim, omitting track already cleared behind other's tail."""
        if not routes:
            return []
        r0=routes[0];rear=self._claim_rear(other,r0)
        if rear<=1e-6:
            return directed_pieces(routes)
        rem=slice_segments(r0.segments,rear,r0.distance)
        pieces=[(s['part_id'],min(s['from_m'],s['to_m'])-r0.length/2,max(s['from_m'],s['to_m'])+r0.length/2,
                 1 if s['to_m']>s['from_m'] else -1) for s in rem]
        if len(routes)>1:
            pieces+=directed_pieces(routes[1:])
        return pieces

    def active_claim_resources(self,other,routes):
        """Protection resources along other's coordinator claim not yet cleared behind its tail."""
        if not routes:
            return set()
        r0=routes[0];rear=self._claim_rear(other,r0)
        if rear<=1e-6:
            return set().union(*(r.resources for r in routes))
        held=self.e.p.held.get(other,set())
        res={r for r in r0.resources if r in held or r not in r0.spans or r0.spans[r][1]>=rear-1e-6}
        for r in routes[1:]:
            res.update(r.resources)
        return res

    def _physically_blocks(self,vehicle,other):
        """True if other is currently stopped/pending in a blocker chain leading to vehicle."""
        rolling=getattr(self.e,'rolling',None)
        p=self.e.p;cur=other;seen=set()
        for _ in range(24):
            if not cur or cur in seen:return False
            seen.add(cur)
            st=rolling.states.get(cur) if rolling else None
            if st is not None and st['speed']>1e-6:return False
            nxt=None
            row=self.last_denial.get(cur)
            if row and (self.e.now-row['last_s'])<=60.0 and row.get('other') and row['other']!=cur:
                if row['other']==vehicle:return True
                nxt=row['other']
            if nxt is None:
                dp_row=self.direction_protection.last_denial.get(cur)
                if dp_row and dp_row[1] and dp_row[1]!=cur:
                    if dp_row[1]==vehicle:return True
                    nxt=dp_row[1]
            if nxt is None:
                if st is None:return False
                route=st['route'];x=st['x']
                reach=min(route.distance,x+2*p.cell+1.0)
                for _,_,r in window(route,x,reach):
                    o=p.owner.get(r)
                    if o is not None and o!=cur:
                        if o==vehicle:return True
                        if nxt is None:nxt=o
                if nxt is None:
                    for _,_,jrs in junction_window_resources(route,x,reach):
                        for r in jrs:
                            o=p.owner.get(r)
                            if o is not None and o!=cur:
                                if o==vehicle:return True
                                if nxt is None:nxt=o
                        if nxt is not None:break
                if nxt is None:
                    for r in p.parked(*route.end,vehicle=cur):
                        o=p.owner.get(r)
                        if o is not None and o!=cur:
                            if o==vehicle:return True
                            if nxt is None:nxt=o
            cur=nxt
        return False

    def ahead_of_claim(self,vehicle,routes,other,claimed):
        """A following train cannot reserve away a leading train's exit.

        Require physical presence ahead on the claimed path and compatible
        travel direction. Branch arrivals and opposing trains keep waiting.
        Actual occupancy and stopping-distance checks always remain active.
        """
        state=self.e.rolling.states.get(other)
        current=state['route'] if state else claimed[0]
        if opposing(directed_pieces(routes),directed_pieces([current])):return False
        progress=state['x'] if state else 0.
        vstate=self.e.rolling.states.get(vehicle) if getattr(self.e,'rolling',None) else None
        if vstate is not None:
            body=vstate['route'].body_resources(vstate['x'])
        else:
            pos=self.e.positions.get(vehicle)
            body=self.e.p.parked(*pos,vehicle=vehicle) if pos is not None else self.e.p.held.get(vehicle,set())
        # The active route matters here, not a later reversal. Let a train
        # physically ahead clear before the following train reverses.
        return any(current.spans[r][0]>progress+1e-5 for r in body & current.spans.keys())

    def begin_dispatch_tick(self):
        self._tick_active=False
        self.cleanup()
        self.direction_protection.cleanup()
        self._dispatch_active=True
        self._tick_rolling_by_part=self._build_rolling_by_part()

    def note_dispatch_start(self,v,route):
        by_part=self.__dict__.get('_tick_rolling_by_part')
        if by_part is not None and route is not None:
            parts=getattr(route,'_parts_set',None)
            if parts is None:
                parts=frozenset(s['part_id'] for s in route.segments)
                route._parts_set=parts
            for pt in parts:
                bucket=by_part.get(pt)
                if bucket is None:by_part[pt]=[v]
                elif v not in bucket:bucket.append(v)

    def end_dispatch_tick(self):
        self._dispatch_active=False
        self._tick_rolling_by_part=None

    def cleanup(self):
        if self._tick_active or self.__dict__.get('_dispatch_active'):
            return
        for v,(task,_,_) in list(self.admission_queue.items()):
            current=self.e.pending.get(v,(None,))[0] or self.e.rolling.states.get(v,{}).get('task')
            if current is not task:self.admission_queue.pop(v)
        for v,(task,_,_,_,_) in list(self.crossing_waiters.items()):
            current=self.e.pending.get(v,(None,))[0] or self.e.rolling.states.get(v,{}).get('task')
            if current is not task or v in self.claims:self.crossing_waiters.pop(v)
        ws=self.__dict__.setdefault('wait_since',{})
        for v,(task,_) in list(ws.items()):
            current=self.e.pending.get(v,(None,))[0] or self.e.rolling.states.get(v,{}).get('task')
            if current is not task or v in self.claims:ws.pop(v)
        for v,(task,route) in list(self.exit_claims.items()):
            state=self.e.rolling.states.get(v)
            pending=self.e.pending.get(v,(None,))[0]
            if state and state['task'] is task:
                if state['x']>route.distance+route.length/2:self.exit_claims.pop(v)
            elif pending is not task:self.exit_claims.pop(v)
        for v,(token,routes,last) in list(self.claims.items()):
            task=(self.e.pending[v][0] if v in self.e.pending else self.e.rolling.states.get(v,{}).get('task'))
            if task is None or token is not self.token(v,task):del self.claims[v]
            else:
                state=self.e.rolling.states.get(v);movement=self.maneuvers.get(v)
                if state and movement and movement['index']==last and routes:
                    prefix=routes[-1]
                    if prefix.start==state['route'].start and prefix.distance<state['route'].distance:
                        if state['x']>prefix.distance+prefix.length/2:self.claims.pop(v)

    def deny(self,vehicle,task,reason,other):
        ws=self.__dict__.setdefault('wait_since',{})
        prev_ws=ws.get(vehicle)
        if prev_ws is None or prev_ws[0] is not task:
            ws[vehicle]=(task,self.e.now)
        key=(vehicle,task.label,reason,other);e=self.e
        row=self.deferrals.setdefault(key,dict(vehicle_id=vehicle,label=task.label,reason=reason,
            other=other,first_s=e.now,last_s=e.now));row['last_s']=e.now
        self.last_denial[vehicle]=row
        return False

    def needs_train_to_clear(self, waiting, candidate):
        """Follow live berth ownership through outstanding admission requests."""
        protection = self.e.p
        pending = [waiting]
        visited = set()
        while pending:
            train = pending.pop()
            if train in visited or train not in self.admission_queue:
                continue
            visited.add(train)
            _, routes, _ = self.admission_queue[train]
            for route in routes:
                for resource in protection.parked(*route.end, vehicle=train):
                    owner = protection.owner.get(resource)
                    if owner == candidate:
                        return True
                    if owner is not None and owner != train:
                        pending.append(owner)
        return False

    def is_oneway_mainline(self,vehicle,task,route):
        """True for a non-maneuver service/background leg ending on a one-way track without counterflow."""
        if vehicle in self.maneuvers or len(task.alternatives)>1 or not task.label.startswith(('service:','background:')):
            return False
        cached=getattr(route,'_oneway_mainline_cache',None)
        if cached is not None and cached[0]==task.label:
            return cached[1]
        if not route.segments:
            route._oneway_mainline_cache=(task.label,False)
            return False
        traffic=self.direction_protection.directions
        end_seg=route.segments[-1]
        end_sign=1 if end_seg['to_m']>end_seg['from_m'] else -1
        ok=True
        if traffic.get(end_seg['part_id'])!={end_sign}:
            ok=False
        else:
            end_plat=self.directions.get(end_seg['part_id'])
            if end_plat and end_plat!={end_sign}:
                ok=False
            elif task.label in self.terminal_arrival_tasks and self.in_reversal_span(end_seg['part_id'],end_seg['to_m'],route.length):
                ok=False
            elif end_berth_window(route,self.e.p)[1]:
                ok=False
            else:
                for s in route.segments:
                    sign=1 if s['to_m']>s['from_m'] else -1
                    allowed=traffic.get(s['part_id'])
                    if not allowed or sign not in allowed:
                        ok=False;break
        route._oneway_mainline_cache=(task.label,ok)
        return ok

    def opposing_moving_train(self,vehicle,pieces,route_res=None,routes=None):
        """Return an active moving train whose authorized remaining path opposes pieces."""
        rolling=getattr(self.e,'rolling',None)
        if not rolling or not pieces:
            return None
        want_parts={p[0] for p in pieces}
        by_part=self.__dict__.get('_tick_rolling_by_part') if (self._tick_active or self.__dict__.get('_dispatch_active')) else None
        states=rolling.states
        if by_part is not None:
            candidates=set()
            for pt in want_parts:
                bucket=by_part.get(pt)
                if bucket:candidates.update(bucket)
            if not candidates:
                return None
            iter_items=((other,states[other]) for other in sorted(candidates) if other in states)
        else:
            iter_items=sorted(states.items())
        for other,state in iter_items:
            if other==vehicle:
                continue
            route=state['route']
            if by_part is None:
                parts=getattr(route,'_parts_set',None)
                if parts is None:
                    parts=frozenset(s['part_id'] for s in route.segments)
                    route._parts_set=parts
                if not (want_parts & parts):
                    continue
            if self._physically_blocks(vehicle,other):
                continue
            task=state['task']
            if routes and self.e.positions.get(vehicle,(None,))[0]==self.e.positions.get(other,(None,))[0] and self.ahead_of_claim(vehicle,[routes[0]],other,[route]):
                continue
            if self.is_oneway_mainline(other,task,route):
                if state['speed']<=1e-6 and state['halted'] and route_res is not None and not (self.e.p.held.get(other,set()) & route_res):
                    continue
                end=route.distance
            elif task.label.startswith(('service:','background:')):
                if state['speed']<=1e-6 and state['halted'] and route_res is not None and not (self.e.p.held.get(other,set()) & route_res):
                    continue
                boundary,_,_=self.scope(route,task)
                if not boundary or other in self.claims:
                    continue
                end=boundary
            elif task.label.startswith('expanded_empty:'):
                if state['speed']<=1e-6:
                    continue
                dp_denial=self.direction_protection.last_denial.get(other)
                if dp_denial and dp_denial[1]==vehicle:
                    continue
                _,braking=self.e.kinematics(other)
                stop_dist=state['speed']**2/(2*braking) if braking>0 else 0.
                brake_end=min(route.distance,state['x']+stop_dist+1e-5)
                if route_res and any(r in route_res for _,_,r in window(route,state['x'],brake_end)):
                    rem_all=slice_segments(route.segments,state['x'],route.distance)
                    if rem_all and opposing(pieces,directed_pieces([SimpleNamespace(segments=rem_all,length=route.length)])):
                        return other
                end=min(route.distance,state['x']+stop_dist+route.length/2+self.e.p.margin+self.e.p.cell)
            else:
                continue
            if end<=state['x']+1e-6:
                continue
            rem=slice_segments(route.segments,state['x'],end)
            if not rem:
                continue
            rem_pieces=directed_pieces([SimpleNamespace(segments=rem,length=route.length)])
            if opposing(pieces,rem_pieces):
                return other
        return None

    def active_exit_resources(self,other,exit_task,exit_route):
        """Protection resources along other's exit_claim not yet cleared behind its tail."""
        state=self.e.rolling.states.get(other)
        if not state or state['task'] is not exit_task:
            return exit_route.resources
        held=self.e.p.held.get(other,set());x=state['x']
        return {r for r in exit_route.resources
                if r in held or r not in exit_route.spans or exit_route.spans[r][1]>=x-1e-6}

    def opposing_corridor_occupant(self,vehicle,corridor):
        """Return an opposing train currently occupying or claiming reversible corridor (part, lo, hi, sign)."""
        part,lo,hi,sign=corridor
        e=self.e;p=e.p;pad=p.length_for(vehicle)/2
        box=[(part,lo-pad,hi+pad,sign)]
        # Check physical occupants on `part` within [lo, hi]
        part_owners=set()
        for r,owner in p.owner.items():
            if owner!=vehicle and r[0]=='cell' and r[1]==part:
                pos=e.positions.get(owner)
                if pos and pos[0]==part and lo-pad<=pos[1]<=hi+pad:
                    part_owners.add(owner)
        for other in sorted(part_owners):
            state=e.rolling.states.get(other) if getattr(e,'rolling',None) else None
            if state:
                rem=slice_segments(state['route'].segments,state['x'],state['route'].distance)
                if rem and opposing(box,directed_pieces([SimpleNamespace(segments=rem,length=state['route'].length)])):
                    return other
            elif other in e.pending:
                other_routes=[r for phases in e.pending_routes.get(other,[]) for r in phases]
                if other_routes and opposing(box,directed_pieces(other_routes)):
                    return other
        # Also check active coordinator claims / exit_claims / direction claims entering `part` opposing `sign`
        for other,(_,other_routes,_) in self.claims.items():
            if other!=vehicle and opposing(box,self.claim_pieces(other,other_routes)):
                return other
        for other,(_,exit_route) in self.exit_claims.items():
            if other!=vehicle and opposing(box,self.exit_pieces(other,exit_route)):
                return other
        return None

    def in_reversal_span(self,part,centre,length):
        h=length/2
        return any(min(centre+h,b)-max(centre-h,a)>1e-6 for a,b in self.reversal_spans.get(part,()))

    def grant(self,vehicle,task,route):
        self.cleanup();e=self.e;p=e.p
        token=self.token(vehicle,task)
        if vehicle in self.claims and self.claims[vehicle][0] is token:
            # A promise through the first platform does not authorize the
            # remaining long leg. Acquire its approach before passing the
            # braking boundary, while retaining the local reversal promise.
            if any(r.end[0]==route.end[0] and abs(r.end[1]-route.end[1])<1e-6
                   for r in self.claims[vehicle][1]):return True
        corridor=self.corridor_entries.get(task.label)
        if corridor is not None:
            blocker=self.opposing_corridor_occupant(vehicle,corridor)
            if blocker is not None:
                self.admission_queue.pop(vehicle,None)
                return self.deny(vehicle,task,'opposing_reversible_corridor',blocker)
        routes,last=self.local_maneuver(vehicle,task,route)
        target=p.parked(*routes[-1].end,vehicle=vehicle);pieces=directed_pieces(routes)
        route_res=set().union(*(local.resources for local in routes))
        def enqueue_target():
            if vehicle not in self.admission_queue:
                self.admission_serial+=1
                self.admission_queue[vehicle]=(task,routes,self.admission_serial)
        def blocker_is_transient(blocker):
            rolling=getattr(e,'rolling',None)
            st=rolling.states.get(blocker) if rolling else None
            if st is not None:
                return st['speed']>1e-6 or (st['x']<=1.0 and not st['halted'] and blocker not in self.last_denial and blocker not in self.direction_protection.last_denial)
            if blocker in e.pending and blocker not in self.last_denial and blocker not in self.direction_protection.last_denial:
                return True
            return False
        def mark_crossing_waiter(blocker):
            # Hold new mainline trains before the crossing only while a
            # transient moving/dwelling train clears, preventing both
            # rush-hour starvation and circular waits.
            if task.label.startswith('expanded_empty:') and blocker_is_transient(blocker):
                self.crossing_waiters[vehicle]=(task,routes,route_res,pieces,blocker)
            else:
                self.crossing_waiters.pop(vehicle,None)
        flow_owner=self.direction_protection.conflicting_claim(vehicle,routes,check_target=True)
        if flow_owner is not None:
            if not blocker_is_transient(flow_owner):
                self.admission_queue.pop(vehicle,None)
            mark_crossing_waiter(flow_owner)
            return self.deny(vehicle,task,'opposing_direction_reserved',flow_owner)
        # Check intermediate berths before entering admission_queue for target.
        # A train blocked upstream at an earlier stop must not freeze unrelated
        # trains competing for its distant future departure berth.
        for prior in routes[:-1]:
            for r in sorted(p.parked(*prior.end,vehicle=vehicle)):
                owner=p.owner.get(r,vehicle)
                if owner!=vehicle:
                    if blocker_is_transient(owner) and routes[0].distance<=600.0:
                        enqueue_target()
                    elif not blocker_is_transient(owner):
                        self.admission_queue.pop(vehicle,None)
                    mark_crossing_waiter(owner)
                    return self.deny(vehicle,task,'destination_occupied',owner)
        # Every stopping/reversal position must be usable. Reserving only
        # the final departure side while the arrival berth is occupied can
        # close a traffic loop through both directions of a corridor.
        for r in sorted(target):
            owner=p.owner.get(r,vehicle)
            if owner!=vehicle:
                # If a revenue terminal arrival was pre-coupled with a missed
                # midday layup whose yard slot is already held by a later
                # long-parked train (>5 min away), decouple the stale yard
                # maneuver so the train can reach its terminal platform and
                # skip the missed layup.
                if (task.label.startswith('service:') and vehicle in self.maneuvers and len(routes)>1
                        and owner in e.pending and e.pending[owner][0].earliest>e.now+300.0):
                    self.end(vehicle)
                    return self.grant(vehicle,task,route)
                enqueue_target()
                mark_crossing_waiter(owner)
                return self.deny(vehicle,task,'destination_occupied',owner)
        # A parked train physically ahead must be allowed to leave before a
        # train behind it promises the same destination. Otherwise the promise
        # itself prevents the path from ever clearing.
        owners={p.owner[r] for local in routes for r in local.resources & p.owner.keys() if p.owner[r]!=vehicle}
        for other in sorted(owners):
            if other in e.pending:
                other_task=e.pending[other][0]
                for choices in e.pending_routes[other]:
                    other_routes,_=self.local_maneuver(other,other_task,choices[0])
                    other_target=p.parked(*other_routes[-1].end,vehicle=other)
                    side_branch_exit=(other_routes[0].start[0]!=routes[0].start[0]
                                      and any(r.resources & route_res for r in other_routes))
                    if target & other_target or opposing(pieces,directed_pieces(other_routes)) or side_branch_exit:
                        if not blocker_is_transient(other):
                            self.admission_queue.pop(vehicle,None)
                        mark_crossing_waiter(other)
                        return self.deny(vehicle,task,'parked_exit_priority',other)
            elif getattr(e,'rolling',None) and other in e.rolling.states:
                other_state=e.rolling.states[other]
                rem=slice_segments(other_state['route'].segments,other_state['x'],other_state['route'].distance)
                if rem and opposing(pieces,directed_pieces([SimpleNamespace(segments=rem,length=other_state['route'].length)])) and not self._physically_blocks(vehicle,other):
                    if not blocker_is_transient(other):
                        self.admission_queue.pop(vehicle,None)
                    mark_crossing_waiter(other)
                    return self.deny(vehicle,task,'opposing_approach',other)
                oe_part,oe_x=other_state['route'].end
                other_berth=p.parked(oe_part,oe_x,vehicle=other)
                same_berth=any(p.parked(*local.end,vehicle=vehicle) & other_berth for local in routes)
                other_den=self.last_denial.get(other)
                other_blocked=((other_den is not None and (e.now-other_den['last_s'])<=10.0) or other in self.direction_protection.last_denial)
                if (same_berth or other_blocked or (self.in_reversal_span(oe_part,oe_x,other_state['route'].length) and (other_berth & route_res))) and not self.ahead_of_claim(vehicle,routes,other,[other_state['route']]):
                    if not blocker_is_transient(other):
                        self.admission_queue.pop(vehicle,None)
                    mark_crossing_waiter(other)
                    return self.deny(vehicle,task,'parked_exit_priority',other)
        for other,(exit_task,exit_route) in self.exit_claims.items():
            if other!=vehicle:
                if target & self.active_exit_resources(other,exit_task,exit_route) and not self.ahead_of_claim(vehicle,routes,other,[exit_route]) and not self._physically_blocks(vehicle,other):
                    self.admission_queue.pop(vehicle,None);mark_crossing_waiter(other)
                    return self.deny(vehicle,task,'local_exit_clearance_promised',other)
                if opposing(pieces,self.exit_pieces(other,exit_route)) and not self._physically_blocks(vehicle,other):
                    self.admission_queue.pop(vehicle,None);mark_crossing_waiter(other)
                    return self.deny(vehicle,task,'opposing_local_exit',other)
        for other,(_,other_routes,_) in self.claims.items():
            if other==vehicle:continue
            if opposing(pieces,self.claim_pieces(other,other_routes)) and not self.ahead_of_claim(vehicle,routes,other,other_routes) and not self._physically_blocks(vehicle,other):
                self.admission_queue.pop(vehicle,None);mark_crossing_waiter(other)
                return self.deny(vehicle,task,'opposing_approach',other)
            other_end=other_routes[-1].end
            other_berth=p.parked(*other_end,vehicle=other)
            if target & other_berth and not self.ahead_of_claim(vehicle,routes,other,other_routes) and not self._physically_blocks(vehicle,other):
                enqueue_target();mark_crossing_waiter(other)
                return self.deny(vehicle,task,'destination_promised',other)
            if self.in_reversal_span(other_end[0],other_end[1],p.length_for(other)) and (other_berth & route_res) and not self.ahead_of_claim(vehicle,routes,other,other_routes) and not self._physically_blocks(vehicle,other):
                self.admission_queue.pop(vehicle,None);mark_crossing_waiter(other)
                return self.deny(vehicle,task,'destination_promised',other)
            if len(self.direction_protection.directions.get(routes[-1].end[0],()))>1 and (target & self.active_claim_resources(other,other_routes)) and not self.ahead_of_claim(vehicle,routes,other,other_routes) and not self._physically_blocks(vehicle,other):
                self.admission_queue.pop(vehicle,None);mark_crossing_waiter(other)
                return self.deny(vehicle,task,'destination_promised',other)
        moving_opposing=self.opposing_moving_train(vehicle,pieces,route_res=route_res,routes=routes)
        if moving_opposing is not None and not self._physically_blocks(vehicle,moving_opposing):
            if not blocker_is_transient(moving_opposing):
                self.admission_queue.pop(vehicle,None)
            mark_crossing_waiter(moving_opposing)
            return self.deny(vehicle,task,'opposing_approach',moving_opposing)
        rolling=getattr(e,'rolling',None)
        if rolling:
            for other,state in sorted(rolling.states.items()):
                if other==vehicle or other in self.claims:
                    continue
                if not self.is_oneway_mainline(other,state['task'],state['route']):
                    continue
                if target & p.parked(*state['route'].end,vehicle=other) and not self.ahead_of_claim(vehicle,routes,other,[state['route']]) and not self._physically_blocks(vehicle,other):
                    enqueue_target()
                    mark_crossing_waiter(other)
                    return self.deny(vehicle,task,'destination_promised',other)
        # Pending dispatch and moving approaches are checked in different
        # engine passes. Keep one persistent arrival order across both, so a
        # new approach cannot repeatedly take a waiting train's destination.
        enqueue_target()
        order=self.admission_queue[vehicle][2]
        for other,(_,waiting_routes,other_order) in self.admission_queue.items():
            if other_order>=order:continue
            if not target & p.parked(*waiting_routes[-1].end,vehicle=other):continue
            # A train already in the waiting train's path must be able to
            # clear it. A queue position is not a physical track reservation.
            if any(p.held.get(vehicle,set()) & r.resources for r in waiting_routes):continue
            if self.needs_train_to_clear(other,vehicle):continue
            # Do not leave the target berth empty while an earlier waiter is
            # still physically blocked on an intermediate crossing track.
            if other in self.crossing_waiters and any(p.owner.get(r,other)!=other for lr in waiting_routes[:-1] for r in p.parked(*lr.end,vehicle=other)):continue
            self.crossing_waiters.pop(vehicle,None)
            return self.deny(vehicle,task,'earlier_merge_request',other)
        held_v=p.held.get(vehicle,set())
        rolling=getattr(e,'rolling',None)
        ws=self.__dict__.setdefault('wait_since',{})
        v_ws=ws.get(vehicle)
        v_since=v_ws[1] if (v_ws is not None and v_ws[0] is task) else None
        for waiter,(w_task,w_routes,w_res,w_pieces,w_blocker) in list(self.crossing_waiters.items()):
            if waiter==vehicle or vehicle==w_blocker:continue
            w_ws=ws.get(waiter)
            w_since=w_ws[1] if (w_ws is not None and w_ws[0] is w_task) else e.now
            if v_since is not None and w_since>v_since+1e-6:continue
            bst=rolling.states.get(w_blocker) if rolling else None
            w_active=((bst is not None and (bst['speed']>1e-6 or (bst['x']<=1.0 and not bst['halted'] and w_blocker not in self.last_denial and w_blocker not in self.direction_protection.last_denial)))
                      or (bst is None and w_blocker in e.pending and w_blocker not in self.last_denial and w_blocker not in self.direction_protection.last_denial))
            if not w_active:
                self.crossing_waiters.pop(waiter,None)
                continue
            if (held_v & w_res) or not (route_res & w_res):
                continue
            if self._physically_blocks(vehicle,waiter) or self._physically_blocks(vehicle,w_blocker):
                continue
            w_prior=set().union(*(p.parked(*wr.end,vehicle=waiter) for wr in w_routes[:-1])) if len(w_routes)>1 else set()
            w_target=p.parked(*w_routes[-1].end,vehicle=waiter)
            w_intermediate=w_res-w_target
            if (opposing(pieces,w_pieces) or (route_res & w_prior) or (target & w_intermediate)) and not self.ahead_of_claim(vehicle,routes,waiter,w_routes):
                self.crossing_waiters.pop(vehicle,None)
                return self.deny(vehicle,task,'yielding_to_crossing_waiter',waiter)
        self.claims[vehicle]=(token,routes,last)
        if self._tick_active:
            self._tick_index_coord_claim(vehicle,routes)
        self.admission_queue.pop(vehicle,None)
        self.crossing_waiters.pop(vehicle,None)
        self.last_denial.pop(vehicle,None)
        return True

    def inwood_blocker(self, approach, requested_at):
        """A due yard train keeps its crossing until its rear and reservations clear."""
        for yard, ready_at in self.inwood_exits.items():
            if ready_at > self.e.now:
                continue
            movement = self.maneuvers[yard]
            moving = self.e.rolling.states.get(yard)
            if ready_at > requested_at and movement['index'] == 0 and moving is None:
                # A later request still parked in storage cannot jump ahead
                # of this arrival. An exit already in motion must clear.
                continue
            for index in range(movement['index'], len(movement['routes'])):
                yard_route = movement['routes'][index]
                if yard_route is None:
                    continue
                shared = yard_route.resources & approach.resources
                if not shared:
                    continue
                if index > movement['index'] or not moving or shared & self.e.p.held[yard]:
                    return yard
                if any(yard_route.spans[r][1] >= moving['x'] for r in shared):
                    return yard
        return None

    def permits(self,vehicle,task,routes):
        if vehicle not in self.vehicles:
            return self.legacy.permits(vehicle,task,routes) if self.legacy else True
        route=routes[0];boundary,tail,prefix=self.scope(route,task);e=self.e;p=e.p
        if self.dyckman_approaches.get(vehicle) == task.label:
            blocker = self.inwood_blocker(route, task.earliest)
            if blocker is not None:
                self.dyckman_waited.add(vehicle)
                return self.deny(vehicle, task, 'waiting_for_inwood_yard_clearance', blocker)
            movement = self.maneuvers.get(vehicle)
            if vehicle in self.dyckman_waited and movement:
                # Another arriving train can already own the storage position
                # needed after this trip, even before its yard exit is due.
                # Do not occupy the crossing it will need to vacate that spot.
                destination = next(r for r in reversed(movement['routes']) if r is not None)
                berth = p.parked(*destination.end, vehicle=vehicle)
                for resource in sorted(berth):
                    owner = p.owner.get(resource, vehicle)
                    if owner != vehicle:
                        return self.deny(vehicle, task, 'destination_occupied', owner)
                self.cleanup()
                for owner, (_, paths, _) in self.claims.items():
                    if owner != vehicle and any(berth & p.parked(*r.end, vehicle=owner) for r in paths):
                        return self.deny(vehicle, task, 'destination_promised', owner)
        # Do not enter a yard throat against a parked train that needs it to
        # leave. Only the local exit is checked, not a distant mainline trip.
        if task.label.startswith('expanded_empty:'):
            owners={p.owner[r] for r in prefix.resources & p.owner.keys() if p.owner[r]!=vehicle}
            for other in sorted(owners):
                if other in e.pending:
                    others=[r for phases in e.pending_routes[other] for r in phases]
                    if opposing(directed_pieces([prefix]),directed_pieces(others)):
                        other_den=self.last_denial.get(other)
                        if not (other_den and other_den['reason']=='parked_opposing_exit' and other_den['other']==vehicle
                                and (e.now-other_den['last_s'])<=60.0 and (e.pending[vehicle][1],vehicle)<(e.pending[other][1],other)):
                            return self.deny(vehicle,task,'parked_opposing_exit',other)
                elif getattr(e,'rolling',None) and other in e.rolling.states and not self._physically_blocks(vehicle,other):
                    other_state=e.rolling.states[other]
                    rem=slice_segments(other_state['route'].segments,other_state['x'],other_state['route'].distance)
                    if rem and opposing(directed_pieces([prefix]),directed_pieces([SimpleNamespace(segments=rem,length=other_state['route'].length)])):
                        return self.deny(vehicle,task,'opposing_local_exit',other)
        if boundary and task.label.startswith('expanded_empty:'):
            flow_owner=self.direction_protection.conflicting_claim(vehicle,[prefix])
            if flow_owner is not None:return self.deny(vehicle,task,'opposing_direction_reserved',flow_owner)
            self.cleanup();pieces=directed_pieces([prefix]);clearance=p.parked(*prefix.end,vehicle=vehicle)
            for other,(_,other_prefix) in self.exit_claims.items():
                if other!=vehicle and opposing(pieces,self.exit_pieces(other,other_prefix)) and not self._physically_blocks(vehicle,other):
                    return self.deny(vehicle,task,'opposing_local_exit',other)
            for other,(_,other_routes,_) in self.claims.items():
                if other!=vehicle:
                    if prefix.resources & p.parked(*other_routes[-1].end,vehicle=other) and not self.ahead_of_claim(vehicle,[prefix],other,other_routes) and not self._physically_blocks(vehicle,other):
                        return self.deny(vehicle,task,'local_exit_clearance_promised',other)
                    if opposing(pieces,self.claim_pieces(other,other_routes)) and not self.ahead_of_claim(vehicle,[prefix],other,other_routes) and not self._physically_blocks(vehicle,other):
                        return self.deny(vehicle,task,'opposing_local_exit',other)
            moving_opposing=self.opposing_moving_train(vehicle,pieces,route_res=prefix.resources)
            if moving_opposing is not None:
                return self.deny(vehicle,task,'opposing_local_exit',moving_opposing)
            self.exit_claims[vehicle]=(task,prefix)
        if self.is_oneway_mainline(vehicle,task,route):
            # On non-maneuver mainline legs ending on a one-way track without
            # counterflow, ExpandedRolling enforces safe spacing and junction
            # exit clearance. Retain all opposing and yard-exit protections.
            self.cleanup()
            corridor=self.corridor_entries.get(task.label)
            if corridor is not None:
                blocker=self.opposing_corridor_occupant(vehicle,corridor)
                if blocker is not None:
                    return self.deny(vehicle,task,'opposing_reversible_corridor',blocker)
            flow_owner=self.direction_protection.conflicting_claim(vehicle,[route])
            if flow_owner is not None:
                return self.deny(vehicle,task,'opposing_direction_reserved',flow_owner)
            pieces=directed_pieces([route])
            target=p.parked(*route.end,vehicle=vehicle)
            for other,(exit_task,exit_route) in self.exit_claims.items():
                if other!=vehicle:
                    if target & self.active_exit_resources(other,exit_task,exit_route) and not self.ahead_of_claim(vehicle,[route],other,[exit_route]) and not self._physically_blocks(vehicle,other):
                        return self.deny(vehicle,task,'local_exit_clearance_promised',other)
                    if opposing(pieces,self.exit_pieces(other,exit_route)) and not self._physically_blocks(vehicle,other):
                        return self.deny(vehicle,task,'opposing_local_exit',other)
            def min_opposing_start(other_routes):
                best=float('inf')
                for r in other_routes:
                    if opposing(pieces,directed_pieces([r])):
                        for res in r.resources:
                            span=route.spans.get(res)
                            if span is not None and span[0]<best:
                                best=span[0]
                return best
            for other,(_,other_routes,_) in self.claims.items():
                if other==vehicle:continue
                if opposing(pieces,self.claim_pieces(other,other_routes)) and not self.ahead_of_claim(vehicle,[route],other,other_routes) and not self._physically_blocks(vehicle,other):
                    # On a long one-way mainline leg, do not hold a train >1 km
                    # back at dispatch for a distant terminal reversal; let it
                    # advance and stop at the local approach signal if needed.
                    if min_opposing_start(other_routes)<=1000.0:
                        return self.deny(vehicle,task,'opposing_approach',other)
                if target & p.parked(*other_routes[-1].end,vehicle=other) and not self.ahead_of_claim(vehicle,[route],other,other_routes) and not self._physically_blocks(vehicle,other):
                    return self.deny(vehicle,task,'destination_promised',other)
            route_owners={p.owner[r] for r in route.resources & p.owner.keys() if p.owner[r]!=vehicle}
            twoway_parts={s['part_id'] for s in route.segments if len(self.direction_protection.directions.get(s['part_id'],()))>1}
            twoway_owners={p.owner[r] for r in route.resources & p.owner.keys() if p.owner[r]!=vehicle and r[0]=='cell' and r[1] in twoway_parts} if twoway_parts else set()
            for other in sorted(route_owners):
                movement=self.maneuvers.get(other)
                if movement and other not in self.claims and not (other in e.pending and e.pending[other][0].label.startswith('expanded_empty:')):
                    rem_routes=[r for r in movement['routes'][movement['index']:] if r is not None]
                    if rem_routes and opposing(pieces,directed_pieces(rem_routes)) and not self._physically_blocks(vehicle,other):
                        if min_opposing_start(rem_routes)<=1000.0:
                            return self.deny(vehicle,task,'opposing_approach',other)
                if other in e.pending:
                    other_task=e.pending[other][0]
                    if other_task.label.startswith('expanded_empty:') and other not in self.claims and not (other_task.earliest<=e.now+180.0 and route.distance<=1000.0 and (p.held.get(other,set()) & target)):
                        continue
                    other_routes=[r for phases in e.pending_routes.get(other,[]) for r in phases]
                    if other_routes and opposing(pieces,directed_pieces(other_routes)):
                        return self.deny(vehicle,task,'opposing_approach',other)
                elif getattr(e,'rolling',None) and other in e.rolling.states:
                    other_state=e.rolling.states[other]
                    oe_part,oe_x=other_state['route'].end
                    if self.in_reversal_span(oe_part,oe_x,other_state['route'].length) and not self.ahead_of_claim(vehicle,[route],other,[other_state['route']]):
                        berth_res=p.parked(oe_part,oe_x,vehicle=other) & route.resources
                        if berth_res:
                            ov_starts=[route.spans[r][0] for r in berth_res if r in route.spans]
                            if not ov_starts or min(ov_starts)<=1000.0:
                                return self.deny(vehicle,task,'parked_exit_priority',other)
                if other in twoway_owners:
                    other_state=e.rolling.states.get(other) if getattr(e,'rolling',None) else None
                    if other_state:
                        rem=slice_segments(other_state['route'].segments,other_state['x'],other_state['route'].distance)
                        if rem and opposing(pieces,directed_pieces([SimpleNamespace(segments=rem,length=other_state['route'].length)])) and not self._physically_blocks(vehicle,other):
                            return self.deny(vehicle,task,'opposing_approach',other)
                    elif other in e.pending:
                        if e.pending[other][0].label.startswith('expanded_empty:') and other not in self.claims:
                            continue
                        other_routes=[r for phases in e.pending_routes.get(other,[]) for r in phases]
                        if not other_routes or opposing(pieces,directed_pieces(other_routes)):
                            return self.deny(vehicle,task,'opposing_approach',other)
                    else:
                        return self.deny(vehicle,task,'opposing_approach',other)
            moving_opposing=self.opposing_moving_train(vehicle,pieces,route_res=route.resources)
            if moving_opposing is not None and not self._physically_blocks(vehicle,moving_opposing):
                ost=e.rolling.states.get(moving_opposing) if getattr(e,'rolling',None) else None
                ov_starts=[route.spans[r][0] for r in (ost['route'].resources if ost else ()) if r in route.spans]
                if not ov_starts or min(ov_starts)<=1000.0:
                    return self.deny(vehicle,task,'opposing_approach',moving_opposing)
            first_part=route.segments[0]['part_id']
            if len(self.direction_protection.directions.get(first_part,()))==1:
                held_v=p.held.get(vehicle,set())
                rolling=getattr(e,'rolling',None)
                ws=self.__dict__.setdefault('wait_since',{})
                v_ws=ws.get(vehicle)
                v_since=v_ws[1] if (v_ws is not None and v_ws[0] is task) else None
                for waiter,(w_task,w_routes,w_res,w_pieces,w_blocker) in list(self.crossing_waiters.items()):
                    if waiter==vehicle or vehicle==w_blocker:continue
                    w_ws=ws.get(waiter)
                    w_since=w_ws[1] if (w_ws is not None and w_ws[0] is w_task) else e.now
                    if v_since is not None and w_since>v_since+1e-6:continue
                    bst=rolling.states.get(w_blocker) if rolling else None
                    w_active=((bst is not None and (bst['speed']>1e-6 or (bst['x']<=1.0 and not bst['halted'] and w_blocker not in self.last_denial and w_blocker not in self.direction_protection.last_denial)))
                              or (bst is None and w_blocker in e.pending and w_blocker not in self.last_denial and w_blocker not in self.direction_protection.last_denial))
                    if not w_active:
                        self.crossing_waiters.pop(waiter,None)
                        continue
                    if (held_v & w_res) or not (route.resources & w_res):
                        continue
                    if self._physically_blocks(vehicle,waiter) or self._physically_blocks(vehicle,w_blocker):
                        continue
                    w_prior=set().union(*(p.parked(*wr.end,vehicle=waiter) for wr in w_routes[:-1])) if len(w_routes)>1 else set()
                    w_target=p.parked(*w_routes[-1].end,vehicle=waiter)
                    w_intermediate=w_res-w_target
                    v_target=p.parked(*route.end,vehicle=vehicle)
                    if (opposing(pieces,w_pieces) or (route.resources & w_prior) or (v_target & w_intermediate)) and not self.ahead_of_claim(vehicle,[route],waiter,w_routes):
                        return self.deny(vehicle,task,'yielding_to_crossing_waiter',waiter)
            return True
        if len(task.alternatives)>1:
            # Multi-berth terminal arrivals must check target berth availability
            # at dispatch so Engine can select an open alternate berth immediately.
            return self.grant(vehicle,task,route)
        if boundary and task.label.startswith(('service:','background:')):
            self.cleanup()
            corridor=self.corridor_entries.get(task.label)
            if corridor is not None:
                blocker=self.opposing_corridor_occupant(vehicle,corridor)
                if blocker is not None:
                    return self.deny(vehicle,task,'opposing_reversible_corridor',blocker)
            app_cache=getattr(route,'_permits_app_cache',None)
            if app_cache is None or app_cache[0]!=boundary:
                app_segs=slice_segments(route.segments,0,boundary)
                if app_segs:
                    app_route=Route(app_segs,p,vehicle)
                    app_cache=(boundary,app_route,directed_pieces([app_route]),p.parked(*app_route.end,vehicle=vehicle))
                else:
                    app_cache=(boundary,None,None,None)
                route._permits_app_cache=app_cache
            _,app_route,app_pieces,app_target=app_cache
            if app_route is not None:
                flow_owner=self.direction_protection.conflicting_claim(vehicle,[app_route])
                if flow_owner is not None:
                    return self.deny(vehicle,task,'opposing_direction_reserved',flow_owner)
                for other,(exit_task,exit_route) in self.exit_claims.items():
                    if other!=vehicle:
                        if opposing(app_pieces,self.exit_pieces(other,exit_route)) and not self._physically_blocks(vehicle,other):
                            return self.deny(vehicle,task,'opposing_local_exit',other)
                        if app_target & self.active_exit_resources(other,exit_task,exit_route) and not self.ahead_of_claim(vehicle,[app_route],other,[exit_route]) and not self._physically_blocks(vehicle,other):
                            return self.deny(vehicle,task,'local_exit_clearance_promised',other)
                for other,(_,other_routes,_) in self.claims.items():
                    if other==vehicle:continue
                    if (opposing(app_pieces,self.claim_pieces(other,other_routes))
                        or bool(app_target & self.active_claim_resources(other,other_routes))) and not self.ahead_of_claim(vehicle,[app_route],other,other_routes) and not self._physically_blocks(vehicle,other):
                        return self.deny(vehicle,task,'opposing_approach',other)
        if boundary:
            self.last_denial.pop(vehicle,None)
            return True
        return self.grant(vehicle,task,tail)

    def approach_limit(self,vehicle,task,route,x,reach):
        flow_limit=self.direction_protection.limit(vehicle,task,route,x,reach);limit=flow_limit
        if not self.is_oneway_mainline(vehicle,task,route):
            boundary,tail,_=self.scope(route,task)
            if boundary and reach>=boundary-1e-7 and not self.grant(vehicle,task,tail):limit=min(limit,boundary)
        if flow_limit<=limit and vehicle in self.direction_protection.last_denial:
            reason,other=self.direction_protection.last_denial[vehicle];self.deny(vehicle,task,reason,other)
        return limit

    def boundary_clear(self,vehicle,entry_part,entry_centre,first_segments):
        """Verify an external boundary entry is physically clear and has no opposing approach."""
        e=self.e;p=e.p
        needed=p.parked(entry_part,entry_centre,vehicle=vehicle)
        if not p.can_acquire(vehicle,needed):
            return False
        if not first_segments:
            return True
        route=Route(first_segments,p,vehicle)
        if getattr(e,'disruptions',None) and e.disruptions.route_blocked([route]):
            return False
        self.cleanup()
        if self.direction_protection.conflicting_claim(vehicle,[route]) is not None:
            return False
        pieces=directed_pieces([route])
        for other,(_,exit_route) in self.exit_claims.items():
            if other!=vehicle and opposing(pieces,self.exit_pieces(other,exit_route)):
                return False
        for other,(_,other_routes,_) in self.claims.items():
            if other!=vehicle and opposing(pieces,self.claim_pieces(other,other_routes)):
                return False
        rolling=getattr(e,'rolling',None)
        if rolling:
            for other,state in sorted(rolling.states.items()):
                if other==vehicle:
                    continue
                rem=slice_segments(state['route'].segments,state['x'],state['route'].distance)
                if rem and opposing(pieces,directed_pieces([SimpleNamespace(segments=rem,length=state['route'].length)])):
                    return False
        route_owners={p.owner[r] for r in route.resources & p.owner.keys() if p.owner[r]!=vehicle}
        for other in sorted(route_owners):
            movement=self.maneuvers.get(other)
            if not movement:
                continue
            rem_routes=[r for r in movement['routes'][movement['index']:] if r is not None]
            if rem_routes and opposing(pieces,directed_pieces(rem_routes)):
                return False
        return True

    def started(self,vehicle,task):
        self.last_denial.pop(vehicle,None)
        if vehicle not in self.vehicles and self.legacy:self.legacy.started(vehicle,task)
