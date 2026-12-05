"""Local terminal admission; long empty journeys keep normal spacing protection.

A train promises its destination only on its final approach, beginning at the
last known platform on the path. This prevents remote platform claims from
blocking the service needed to clear the empty train's route.
"""
from physical_core import Route
from types import SimpleNamespace
from expanded_rolling import junction_windows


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
    def __init__(self,engine,vehicles,legacy=None,platforms=None,directions=None,traffic_directions=None):
        self.e=engine;self.vehicles=set(vehicles);self.legacy=legacy
        self.platforms=platforms or {};self.claims={};self.deferrals={};self.last_denial={}
        self.maneuvers={};self.directions=directions or {};self.exit_claims={}
        self.admission_queue={};self.admission_serial=0
        self.inwood_exits = {}
        self.dyckman_approaches = {}
        self.dyckman_waited = set()
        from expanded_direction import DirectionProtection
        self.direction_protection=DirectionProtection(engine,traffic_directions if traffic_directions is not None else self.directions)

    def __getattr__(self,name):
        if self.legacy is None:raise AttributeError(name)
        return getattr(self.legacy,name)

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
                    lo,hi=sorted((s['from_m'],s['to_m']))
                    for x in self.platforms.get(s['part_id'],()):
                        if lo<=x<=hi:
                            d=cursor+abs(x-s['from_m'])
                            h=route.length/2
                            if route.length<d<route.distance-route.length and h<=x<=self.e.p.lengths[s['part_id']]-h:
                                positions.append(d)
                    cursor+=s['length_m']
            boundary=max(positions,default=0.)
            if task.label.startswith('service:'):
                first=route.segments[0];part=first['part_id']
                sign=1 if first['to_m']>first['from_m'] else -1
                # A prescribed one-direction approach can be used while the
                # berth clears. Stop with the full train before the first
                # junction (including unused crossovers); keep unknown or
                # two-way approaches local.
                if self.directions.get(part)=={sign}:
                    distance=0.
                    for segment in route.segments:
                        if segment['part_id']!=part:
                            boundary=max(0.,distance-route.length/2-self.e.p.margin_for(part)/2-1e-5)
                            for enter,leave in junction_windows(route,0,distance):
                                boundary=min(boundary,max(0.,enter-1e-5))
                            break
                        distance+=segment['length_m']
            tail=Route(slice_segments(route.segments,boundary,route.distance),self.e.p,route.vehicle) if boundary else route
            prefix=Route(slice_segments(route.segments,0,min(positions)),self.e.p,route.vehicle) if positions else route
            route.admission_scope=(boundary,tail,prefix)
        return route.admission_scope

    def exit_pieces(self,vehicle,route):
        state=self.e.rolling.states.get(vehicle)
        rear=max(0.,state['x']-route.length/2-self.e.p.margin/2) if state else 0.
        return [(s['part_id'],min(s['from_m'],s['to_m'])-route.length/2,max(s['from_m'],s['to_m'])+route.length/2,
                 1 if s['to_m']>s['from_m'] else -1)
                for s in slice_segments(route.segments,rear,route.distance)]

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
        held=self.e.p.held.get(vehicle,set())
        # The active route matters here, not a later reversal. Let a train
        # physically ahead clear before the following train reverses.
        return any(current.spans[r][0]>progress+1e-5 for r in held & current.spans.keys())

    def cleanup(self):
        for v,(task,_,_) in list(self.admission_queue.items()):
            current=self.e.pending.get(v,(None,))[0] or self.e.rolling.states.get(v,{}).get('task')
            if current is not task:self.admission_queue.pop(v)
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

    def grant(self,vehicle,task,route):
        self.cleanup();e=self.e;p=e.p
        token=self.token(vehicle,task)
        if vehicle in self.claims and self.claims[vehicle][0] is token:
            # A promise through the first platform does not authorize the
            # remaining long leg. Acquire its approach before passing the
            # braking boundary, while retaining the local reversal promise.
            if any(r.end[0]==route.end[0] and abs(r.end[1]-route.end[1])<1e-6
                   for r in self.claims[vehicle][1]):return True
        routes,last=self.local_maneuver(vehicle,task,route)
        if vehicle not in self.admission_queue:
            self.admission_serial+=1
            self.admission_queue[vehicle]=(task,routes,self.admission_serial)
        flow_owner=self.direction_protection.conflicting_claim(vehicle,routes)
        if flow_owner is not None:return self.deny(vehicle,task,'opposing_direction_reserved',flow_owner)
        target=p.parked(*routes[-1].end,vehicle=vehicle);pieces=directed_pieces(routes)
        # Every stopping/reversal position must be usable. Reserving only
        # the final departure side while the arrival berth is occupied can
        # close a traffic loop through both directions of a corridor.
        berths=set().union(*(p.parked(*r.end,vehicle=vehicle) for r in routes))
        for r in sorted(berths):
            owner=p.owner.get(r,vehicle)
            if owner!=vehicle:return self.deny(vehicle,task,'destination_occupied',owner)
        # A parked train physically ahead must be allowed to leave before a
        # train behind it promises the same destination. Otherwise the promise
        # itself prevents the path from ever clearing.
        owners={p.owner[r] for local in routes for r in local.resources & p.owner.keys() if p.owner[r]!=vehicle}
        for other in sorted(owners):
            if other not in e.pending:continue
            other_task=e.pending[other][0]
            for choices in e.pending_routes[other]:
                other_routes,_=self.local_maneuver(other,other_task,choices[0])
                other_target=p.parked(*other_routes[-1].end,vehicle=other)
                if target & other_target or opposing(pieces,directed_pieces(other_routes)):
                    return self.deny(vehicle,task,'parked_exit_priority',other)
        for other,(_,exit_route) in self.exit_claims.items():
            if other!=vehicle:
                if target & p.parked(*exit_route.end,vehicle=other) and not self.ahead_of_claim(vehicle,routes,other,[exit_route]):
                    return self.deny(vehicle,task,'local_exit_clearance_promised',other)
                if opposing(pieces,self.exit_pieces(other,exit_route)):
                    return self.deny(vehicle,task,'opposing_local_exit',other)
        for other,(_,other_routes,_) in self.claims.items():
            if other==vehicle:continue
            if opposing(pieces,directed_pieces(other_routes)) and not self.ahead_of_claim(vehicle,routes,other,other_routes):return self.deny(vehicle,task,'opposing_approach',other)
            if target & p.parked(*other_routes[-1].end,vehicle=other) and not self.ahead_of_claim(vehicle,routes,other,other_routes):return self.deny(vehicle,task,'destination_promised',other)
        # Pending dispatch and moving approaches are checked in different
        # engine passes. Keep one persistent arrival order across both, so a
        # new approach cannot repeatedly take a waiting train's destination.
        order=self.admission_queue[vehicle][2]
        for other,(_,waiting_routes,other_order) in self.admission_queue.items():
            if other_order>=order:continue
            if not target & p.parked(*waiting_routes[-1].end,vehicle=other):continue
            # A train already in the waiting train's path must be able to
            # clear it. A queue position is not a physical track reservation.
            if any(p.held.get(vehicle,set()) & r.resources for r in waiting_routes):continue
            if self.needs_train_to_clear(other,vehicle):continue
            return self.deny(vehicle,task,'earlier_merge_request',other)
        self.claims[vehicle]=(token,routes,last)
        self.admission_queue.pop(vehicle,None)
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
                        return self.deny(vehicle,task,'parked_opposing_exit',other)
        if boundary and task.label.startswith('expanded_empty:'):
            flow_owner=self.direction_protection.conflicting_claim(vehicle,[prefix])
            if flow_owner is not None:return self.deny(vehicle,task,'opposing_direction_reserved',flow_owner)
            self.cleanup();pieces=directed_pieces([prefix]);clearance=p.parked(*prefix.end,vehicle=vehicle)
            for other,(_,other_prefix) in self.exit_claims.items():
                if other!=vehicle and opposing(pieces,self.exit_pieces(other,other_prefix)):
                    return self.deny(vehicle,task,'opposing_local_exit',other)
            for other,(_,other_routes,_) in self.claims.items():
                if other!=vehicle:
                    if clearance & p.parked(*other_routes[-1].end,vehicle=other):
                        return self.deny(vehicle,task,'local_exit_clearance_promised',other)
                    if opposing(pieces,directed_pieces(other_routes)):
                        return self.deny(vehicle,task,'opposing_local_exit',other)
            self.exit_claims[vehicle]=(task,prefix)
        return True if boundary else self.grant(vehicle,task,tail)

    def approach_limit(self,vehicle,task,route,x,reach):
        boundary,tail,_=self.scope(route,task)
        flow_limit=self.direction_protection.limit(vehicle,task,route,x,reach);limit=flow_limit
        if boundary and reach>=boundary-1e-7 and not self.grant(vehicle,task,tail):limit=min(limit,boundary)
        if flow_limit<=limit and vehicle in self.direction_protection.last_denial:
            reason,other=self.direction_protection.last_denial[vehicle];self.deny(vehicle,task,reason,other)
        return limit

    def started(self,vehicle,task):
        if vehicle not in self.vehicles and self.legacy:self.legacy.started(vehicle,task)
