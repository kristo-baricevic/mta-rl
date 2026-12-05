"""Pure current-state and published-route features for the v3 learner."""
from dataclasses import dataclass
from rl_environment import Observation

MAX_CHANGES=6
EXTRA_FEATURES=('current_speed_limit',)+tuple(
    name for i in range(MAX_CHANGES) for name in
    (f'limit_{i+1}',f'limit_distance_{i+1}',f'limit_present_{i+1}'))+(
    'departure_lateness','arrival_target_lateness','at_station','terminal_movement',
    'route_provisional','physical_exit_clear','any_physical_exit_clear','protected_distance','phase_remaining','next_phase_wait')
EXTRA_SCALES=(20,)+(20,2000,1)*MAX_CHANGES+(300,300,1,1,1,1,1,2000,2000,300)

def speed_profile(segments,x):
    """Limits in travel order; distance is path length, not map-coordinate sign."""
    current=None;changes=[];cursor=0.;last=None
    for segment in segments:
        end=cursor+segment['length_m'];cap=segment['speed_cap_m_s']
        if end>x+1e-8:
            if current is None:current=last=cap
            elif abs(cap-last)>1e-8:
                changes.append((cap,max(0.,cursor-x)));last=cap
        cursor=end
    if current is None:current=segments[-1]['speed_cap_m_s']
    if len(changes)>MAX_CHANGES:raise ValueError('Speed profile exceeds observation capacity')
    return current,tuple(changes)

@dataclass(frozen=True)
class PlanningObservation(Observation):
    current_speed_limit_m_s:float
    upcoming_speed_limits:tuple
    departure_lateness_s:float
    arrival_target_lateness_s:float
    at_station:bool
    terminal_movement:bool
    route_provisional:bool
    physical_exit_clear:bool
    any_physical_exit_clear:bool
    protected_distance_m:float
    phase_remaining_m:float
    next_phase_wait_s:float

    def vector(self):
        extra=[self.current_speed_limit_m_s]
        for i in range(MAX_CHANGES):
            extra.extend((*self.upcoming_speed_limits[i],1.) if i<len(self.upcoming_speed_limits) else (0.,0.,0.))
        extra.extend((self.departure_lateness_s,self.arrival_target_lateness_s,float(self.at_station),
            float(self.terminal_movement),float(self.route_provisional),float(self.physical_exit_clear),
            float(self.any_physical_exit_clear),self.protected_distance_m,self.phase_remaining_m,self.next_phase_wait_s))
        return super().vector()+tuple(extra)

def enrich(env,base):
    e=env.sim.engine;vehicle=base.vehicle_id
    rolling=e.rolling.states.get(vehicle) if e.rolling else None
    terminal=e.service_motion.states.get(vehicle) if e.service_motion else None
    pending=e.pending.get(vehicle);provisional=False;next_wait=0.
    if terminal:
        task=terminal['task'];routes=terminal['routes'][terminal['phase']:];x=terminal['x']
        phase=terminal['phase'];phases=terminal['phases'][phase:]
        is_terminal=True;at_station=phase==0 and terminal['record'] is None
    elif rolling:
        task=rolling['task'];routes=[rolling['route']];x=rolling['x'];phases=task.alternatives[0]
        is_terminal=False;at_station=rolling['record'] is None
    elif pending:
        task,_=pending;choice=task.preferred_choice if task.preferred_choice is not None else 0
        routes=e.pending_routes[vehicle][choice];phases=task.alternatives[choice];x=0.
        provisional=len(task.alternatives)>1
        is_terminal=not bool(e.rolling and e.rolling.eligible(task,phases,routes[0]));at_station=True
    else:
        raise AssertionError('Active v3 service has no current task')
    segments=[segment for route in routes for segment in route.segments]
    cap,changes=speed_profile(segments,x)
    # Active operating stop: current permitted speed is zero. Neither onset
    # before it happens nor the future clearance time is exposed to the model.
    if getattr(e,'controlled_stops',None) and e.controlled_stops.blocked(vehicle):cap=0.
    if len(phases)>1:next_wait=phases[1].get('pause_before_s',0.)
    route=routes[0];phase_remaining=max(0.,route.distance-x)
    protected=phase_remaining
    for resource,(enter,leave) in route.spans.items():
        if leave>x-1e-7 and e.p.owner.get(resource,vehicle)!=vehicle:
            protected=min(protected,max(0.,enter-x-1e-5))
    # This is physical clearance now, not a prediction of coordinator admission.
    if is_terminal:
        needed=(route.remaining(x)|set().union(*(r.resources for r in routes[1:]))) if terminal else set().union(*(r.resources for r in routes))
        exit_clear=e.p.can_acquire(vehicle,needed)
    else:exit_clear=protected>1e-6
    any_clear=exit_clear
    if pending and is_terminal and not any_clear:
        any_clear=any(e.p.can_acquire(vehicle,set().union(*(r.resources for r in alternative)))
            for alternative in e.pending_routes[vehicle])
    if pending and getattr(e,'disruptions',None):
        exit_clear=exit_clear and not e.disruptions.route_blocked(routes,announced_only=True)
        any_clear=any(not e.disruptions.route_blocked(alternative,announced_only=True) and
            e.p.can_acquire(vehicle,set().union(*(r.resources for r in alternative)))
            for alternative in e.pending_routes[vehicle])
        if all(e.disruptions.route_blocked(alternative,announced_only=True) for alternative in e.pending_routes[vehicle]):cap=0.
    duty=env.duties[base.trip_id];rows=env.sim.times[duty['source_trip_id']]
    leg=int(task.label.rsplit(':',1)[1]);epoch=duty['service_epoch_utc_s']
    departure=epoch+rows[leg].get('departure_s',rows[leg]['arrival_s'])
    target=task.target if task.target is not None else epoch+rows[leg+1]['arrival_s']
    values=vars(base).copy();values['remaining_m']=sum(r.distance for r in routes)-x
    return PlanningObservation(**values,current_speed_limit_m_s=cap,upcoming_speed_limits=changes,
        departure_lateness_s=e.now-departure,arrival_target_lateness_s=e.now-target,
        at_station=at_station,terminal_movement=is_terminal,route_provisional=provisional,
        physical_exit_clear=exit_clear,protected_distance_m=protected,
        any_physical_exit_clear=any_clear,phase_remaining_m=phase_remaining,next_phase_wait_s=next_wait)
