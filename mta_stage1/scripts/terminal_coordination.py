"""Coordinate the existing Canarsie yard exit with a promised platform.

Claims restrict dispatch only. Physical reservations remain authoritative.
Only a pending passenger departure may vacate an occupied promised platform;
an occupant that needs the yard is never asked to pass an opposing yard train.
"""
from physical_core import Route,Motion,Task
import copy

class TerminalCoordinator:
    def __init__(self,engine,protect_service=False):
        self.e=engine;self.requests={};self.claims={};self.history=[];self.wakeups=set()
        self.protect_service=protect_service;self.deferrals={}

    def exit(self,vehicle,name,phases,earliest):
        assert vehicle not in self.requests and len(phases)==2
        first,second=copy.deepcopy(phases)
        routes=[Route(p['segments'],self.e.p,vehicle) for p in [first,second]]
        assert routes[0].end==routes[1].start or (
            routes[0].end[0]==routes[1].start[0] and abs(routes[0].end[1]-routes[1].start[1])<1e-5)
        # The waiting position must fit the whole train and be clear of the
        # terminal junction. It remains an exclusively occupied yard position.
        parked=self.e.p.parked(*routes[0].end,vehicle=vehicle)
        assert not any(r[0]=='switch' and r[1].startswith('canarsie_throat') for r in parked)
        request=dict(name=name,target=routes[1].end,earliest=earliest,
            target_cells={r for r in self.e.p.parked(*routes[1].end,vehicle=vehicle) if r[0]=='cell'},
            stage_resources=routes[0].resources,
            horizon=sum(self.e.motion_for(vehicle,p['segments']).duration for p in [first,second])+second.get('pause_before_s',0))
        self.requests[vehicle]=request
        stage=yield Task(name+':stage',[[first]],earliest)
        result=yield Task(name+':platform',[[second]],self.e.now)
        claim=self.claims.pop(vehicle)
        claim['platform_arrival_s']=self.e.now
        del self.requests[vehicle]
        return dict(result,start_s=stage['start_s'],motion_start_s=stage['motion_start_s'])

    def permits(self,vehicle,task,routes):
        e=self.e;p=e.p
        # A competing arrival cannot take a promised stopping position. The
        # occupant may depart, and independent movements are still permitted.
        endpoint_cells={r for r in p.parked(*routes[-1].end,vehicle=vehicle) if r[0]=='cell'}
        for owner in self.claims:
            if owner!=vehicle and endpoint_cells & self.requests[owner]['target_cells']:
                return False
        if self.protect_service:
            def defer(reason,other):
                key=(vehicle,task.label,reason,other)
                if key not in self.deferrals:self.deferrals[key]=dict(vehicle_id=vehicle,label=task.label,reason=reason,other=other,first_s=e.now,last_s=e.now)
                self.deferrals[key]['last_s']=e.now
                return False
            # An empty return must not occupy the platform promised to an
            # imminent yard return that supplies a passenger departure.
            if task.label=='myrtle_continue_empty_to_canarsie':
                for owner,request in self.requests.items():
                    if owner!=vehicle and request['earliest']<=e.now+120 and endpoint_cells & request['target_cells']:
                        return defer('keep_platform_for_imminent_yard_return',owner)
            # Clear a ready passenger departure before admitting a conflicting
            # arrival/storage move. Never hold the train that blocks its exit.
            if task.label=='park_canarsie' or (task.label.startswith('service:') and len(task.alternatives)>1):
                for other,(departing,_) in e.pending.items():
                    if other==vehicle or not (departing.label.startswith('service:') and departing.label.endswith(':0')):continue
                    dep_routes=e.pending_routes[other]
                    if len(dep_routes)!=1:continue
                    needed=set().union(*(r.resources for r in dep_routes[0]))
                    # With no shared track/switch resource, clear stays zero.
                    # Avoid rebuilding motion profiles for unrelated services.
                    if not any(needed & route.resources for route in routes):continue
                    if not p.can_acquire(other,needed):continue
                    elapsed=0.;clear=0.
                    for phase,route in zip(task.alternatives[e.pending_routes[vehicle].index(routes)],routes):
                        elapsed+=phase.get('pause_before_s',0);motion=e.motion_for(vehicle,phase['segments'])
                        for resource in needed & route.resources:
                            leave=route.spans.get(resource,(0,route.distance))[1]
                            clear=max(clear,elapsed+motion.time_at(min(route.distance,max(0,leave))))
                        elapsed+=motion.duration
                    if clear and departing.earliest<e.now+clear:
                        return defer('passenger_departure_before_conflicting_move',other)
        request=self.requests.get(vehicle)
        if request is None or task.label!=request['name']+':stage':return True
        if any(owner!=vehicle and request['target_cells'] & self.requests[owner]['target_cells']
               for owner in self.claims):return False
        owners={p.owner[r] for r in request['target_cells'] if r in p.owner and p.owner[r]!=vehicle}
        for owner in owners:
            if owner not in e.pending:return False
            departing,_=e.pending[owner]
            choices=e.pending_routes[owner]
            if not (departing.label.startswith('service:') and departing.label.endswith(':0')
                    and len(choices)==1 and len(choices[0])==1):return False
            departure=choices[0][0]
            if departure.start[0]!=request['target'][0] or abs(departure.start[1]-request['target'][1])>1e-5:
                return False
            if departure.resources & request['stage_resources']:return False
            if departing.earliest>e.now+request['horizon']:
                when=departing.earliest-request['horizon'];key=(vehicle,task.label,when)
                if key not in self.wakeups:
                    e.event(when,2,'wake',vehicle,None);self.wakeups.add(key)
                return False
        return True

    def started(self,vehicle,task):
        request=self.requests.get(vehicle)
        if request is None:return
        if task.label==request['name']+':stage':
            assert vehicle not in self.claims
            row=dict(vehicle_id=vehicle,movement=request['name'],stage_start_s=self.e.now,
                platform=list(request['target']),platform_move_start_s=None,platform_arrival_s=None,
                platform_owners_at_stage_start=sorted({self.e.p.owner[r] for r in request['target_cells']
                    if r in self.e.p.owner and self.e.p.owner[r]!=vehicle}))
            self.claims[vehicle]=row;self.history.append(row)
        elif task.label==request['name']+':platform':
            self.claims[vehicle]['platform_move_start_s']=self.e.now

    def report(self):
        return dict(staged_exits=len(self.history),
            staged_while_platform_occupied=sum(bool(r['platform_owners_at_stage_start']) for r in self.history),
            completed_exits=sum(r['platform_arrival_s'] is not None for r in self.history),
            open_claims=sorted(self.claims),pending_exit_requests=sorted(self.requests))
