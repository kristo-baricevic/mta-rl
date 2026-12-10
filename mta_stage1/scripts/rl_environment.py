"""L-only 20-second collection loop. No neural learner or passenger rewards yet.

Trip IDs identify learning episodes; vehicle IDs identify continuing trains.
The legacy timetable runner is deliberately independent of this adapter.
"""
from dataclasses import dataclass
import math

SPEEDS=(0.,.25,.5,.75,1.)

@dataclass(frozen=True)
class Observation:
    trip_id:str
    vehicle_id:str
    time_s:float
    speed_m_s:float
    remaining_m:float
    next_stop_lateness_s:float
    remaining_stops:int
    nearest_train_ahead_m:float
    ready_in_s:float
    locked_movement:bool
    action_mask:tuple[bool,...]

    def vector(self):
        return (self.speed_m_s,self.remaining_m,self.next_stop_lateness_s,
                self.remaining_stops,self.nearest_train_ahead_m,self.ready_in_s,float(self.locked_movement))

@dataclass(frozen=True)
class RLStep:
    observations:dict
    rewards:dict
    terminated:dict
    truncated:dict
    elapsed_s:float
    done:bool

class TimedRLEnvironment:
    def __init__(self,simulator_factory=None,interval_s=20.,control_version='legacy',punctuality_reward=True,passenger_factory=None,service_only=False):
        if not math.isfinite(interval_s) or interval_s<=0:raise ValueError('Positive finite decision interval required.')
        self.factory=simulator_factory;self.interval_s=interval_s;self.sim=None
        if control_version not in ('legacy','punctuality_v2','punctuality_v3'):raise ValueError('Unknown control version')
        self.control_version=control_version;self.extended=control_version!='legacy'
        self.punctuality_reward=punctuality_reward
        self.passenger_factory=passenger_factory;self.passengers=None
        self.service_only=service_only

    def reset(self):
        if getattr(self,'_snapshot_restored',False):raise RuntimeError('Restored state continues with step(); create the next scenario through its factory')
        from run_physical_baseline import LBaseline
        self.sim=self.factory() if self.factory else LBaseline('calibrated_service',24)
        if self.service_only:self.sim.engine.serializable_programs=True
        self.passengers=self.passenger_factory(self.sim) if self.passenger_factory else None
        if self.passengers:self.passengers.bind(self.sim)
        if self.extended:
            from terminal_control import ServiceMotion
            self.sim.engine.service_motion=ServiceMotion(self.sim.engine)
        self.sim.initialize();self.done=False;self.stop_cursor=0;self.progress={};self.finished=set();self.reward_events=[]
        self.trajectory_cursor=0;self.trajectories={}
        self._load_schedule()
        self.departures={};self.arrivals={};self.move_cursor=0;self.punctuality_penalty=0.
        if self.passengers:self.passengers.advance(self.sim.engine.now,before_decision=True)
        return self.observe()

    def attach_checkpoint(self,sim,passengers=None,*,begin_scoring=True):
        """Attach to an already-initialized, warmed-up (sim, passengers) checkpoint."""
        self.sim=sim;self.passengers=passengers
        if self.passengers is not None:self.sim.passenger_bridge=self.passengers
        if self.service_only:self.sim.engine.serializable_programs=True
        if self.extended and self.sim.engine.service_motion is None:
            from terminal_control import ServiceMotion
            self.sim.engine.service_motion=ServiceMotion(self.sim.engine)
        self.done=self.sim.engine.now>=self.sim.cutoff
        self.progress={};self.reward_events=[]
        self._load_schedule()
        for row in self.sim.stops:
            trip=row['instance_id'];index=self.progress.get(trip,0)
            if row['stop_id']!=self.expected(trip)[index]['stop_id']:raise AssertionError('Checkpoint stop order differs')
            self.progress[trip]=index+1
        self.stop_cursor=len(self.sim.stops)
        self.finished={trip for trip,r in self.sim.records.items() if r['arrival_s'] is not None}
        self.trajectory_cursor=0;self.trajectories={}
        self.departures={};self.arrivals={};self.move_cursor=len(self.sim.engine.moves);self.punctuality_penalty=0.
        if self.passengers is not None:
            if begin_scoring:self.passengers.begin_scoring(self.sim.engine.now)
            self.passengers.advance(self.sim.engine.now,before_decision=True)
        return self.observe()

    def _load_schedule(self):
        if hasattr(self.sim,'passenger_schedule'):
            duties,trips,_=self.sim.passenger_schedule()
            self.duties=duties;self._trip_stops=trips
        else:
            self.duties={d['instance_id']:d for rows in self.sim.duties.values() for d in rows}
            self._trip_stops=None

    def trip_stops(self,trip):
        if getattr(self,'_trip_stops',None) is not None:
            return self._trip_stops[trip]
        return self.sim.times[self.duties[trip]['source_trip_id']]

    def __getstate__(self):
        state=dict(vars(self));state['factory']=None;state['passenger_factory']=None
        state['_snapshot_restored']=True
        return state

    def expected(self,trip):
        return self.trip_stops(trip)[1:]

    def observe(self):
        if self.sim is None:raise RuntimeError('Reset first.')
        e=self.sim.engine;result={}
        # Histories grow all day; only newly added movements need indexing.
        # Keep references so online rolling traces continue updating in place.
        for row in e.trajectories[self.trajectory_cursor:]:
            self.trajectories.setdefault(row[0],[]).append(row)
        self.trajectory_cursor=len(e.trajectories)
        active={};positions=dict(e.positions)
        for vehicle,rows in self.trajectories.items():
            row=next((r for r in reversed(rows) if r[1]<=e.now),None)
            if row is not None and e.now<=row[2]:
                _,start,_,route,motion=row;x,speed=motion.at(e.now-start)
                active[vehicle]=(route,x,speed);positions[vehicle]=route.point_at(x)
        for trip,r in sorted(self.sim.records.items()):
            if r['arrival_s'] is not None:continue
            vehicle=r['vehicle_id'];s=e.rolling.states.get(vehicle) if e.rolling else None
            terminal=e.service_motion.states.get(vehicle) if e.service_motion else None
            pending=e.pending.get(vehicle);speed=0.;distance=0.;ready=0.;direction=0
            if self.service_only:
                task=terminal['task'] if terminal else s['task'] if s else pending[0] if pending else None
                if task is None or not task.label.startswith('service:'+trip+':'):continue
            controlled=False
            if terminal:
                controlled=True;speed=terminal['speed']
                distance=terminal['route'].distance-terminal['x']+sum(r.distance for r in terminal['routes'][terminal['phase']+1:])
                ready=max(0.,terminal['ready']-e.now)
            elif s:
                controlled=True;speed=s['speed'];distance=s['route'].distance-s['x']
                direction=1 if s['route'].end[1]>s['route'].start[1] else -1
            elif pending:
                task,_=pending;ready=max(0.,task.earliest-e.now)
                routes=e.pending_routes[vehicle]
                controlled=self.extended or bool(e.rolling and e.rolling.eligible(task,task.alternatives[0],routes[0][0]))
                distance=sum(r.distance for r in routes[0]) if self.extended else routes[0][0].distance
                direction=1 if routes[0][0].end[1]>routes[0][0].start[1] else -1
            else:
                if vehicle in active:
                    route,x,speed=active[vehicle];distance=route.distance-x
            part,pos=positions[vehicle];ahead=1e6
            if direction:
                for other in sorted(e.positions):
                    if other==vehicle:continue
                    otherpart,otherpos=positions[other]
                    gap=(otherpos-pos)*direction
                    if otherpart==part and gap>0:ahead=min(ahead,gap)
            index=self.progress.get(trip,0);stops=self.expected(trip)
            target=self.duties[trip]['service_epoch_utc_s']+stops[index]['arrival_s']
            mask=(True,)*5 if controlled else (False,False,False,False,True)
            result[trip]=Observation(trip,vehicle,e.now,speed,distance,e.now-target,len(stops)-index,ahead,ready,not controlled,mask)
            if self.control_version=='punctuality_v3':
                from planning_observations import enrich
                result[trip]=enrich(self,result[trip])
        return result

    def step(self,actions):
        if self.sim is None:raise RuntimeError('Reset first.')
        if self.done:raise RuntimeError('Run ended; reset explicitly.')
        before=self.observe()
        if set(actions)!=set(before):raise ValueError('One action per observed trip required.')
        for trip,action in actions.items():
            if type(action) is not int or not 0<=action<len(SPEEDS) or not before[trip].action_mask[action]:
                raise ValueError('Action is outside the allowed mask.')
        e=self.sim.engine;start=e.now;end=min(start+self.interval_s,self.sim.cutoff)
        while e.now<end:
            if self.passengers:self.passengers.prepare(actions)
            requests={};allowed=set()
            for vehicle,(task,_) in e.pending.items():
                if not task.label.startswith('service:'):continue
                trip=task.label[8:].rsplit(':',1)[0]
                if trip not in actions:continue # New trip waits for next decision boundary.
                if self.extended and actions[trip]==0:continue # Hold without acquiring an exit route.
                if self.passengers and not self.passengers.allows_departure(trip):continue
                allowed.add(vehicle)
                routes=e.pending_routes[vehicle]
                controllable=bool(e.rolling and e.rolling.eligible(task,task.alternatives[0],routes[0][0]))
                requests[vehicle]=tuple(SPEEDS[actions[trip]] if controllable else 1. for _ in task.alternatives)
            pending_before={v:t.label for v,(t,_) in e.pending.items()} if self.passengers else None
            e.dispatch(requests,service_actions=allowed)
            if self.passengers:self.passengers.dispatched(pending_before)
            if e.service_motion:
                for vehicle,s in e.service_motion.states.items():
                    trip=s['task'].label[8:].rsplit(':',1)[0]
                    if trip in actions:e.service_motion.fractions[vehicle]=SPEEDS[actions[trip]]
            if e.rolling:
                for vehicle,s in e.rolling.states.items():
                    if not s['task'].label.startswith('service:'):continue
                    trip=s['task'].label[8:].rsplit(':',1)[0]
                    if trip in actions:
                        if s.get('expanded'):
                            s['fraction']=SPEEDS[actions[trip]]
                        else:
                            s['cap']=s['route'].segments[0]['speed_cap_m_s']*SPEEDS[actions[trip]]
                            s['dynamic_cap']=True
            is_journey=self.passengers is not None and hasattr(self.passengers,'request')
            target=end if (not self.passengers or is_journey) else self.passengers.next_time(end)
            e.advance_once(target)
            if self.passengers:self.passengers.advance(e.now,before_decision=e.now>=end)
        rewards={trip:0. for trip in before};terminated={trip:False for trip in before}
        for row in self.sim.stops[self.stop_cursor:]:
            trip=row['instance_id'];index=self.progress.get(trip,0);expected=self.expected(trip)
            if index>=len(expected):raise AssertionError('Duplicate final stop.')
            if row['stop_id']!=expected[index]['stop_id']:raise AssertionError('Out-of-order scheduled stop.')
            self.progress[trip]=index+1;rewards[trip]=rewards.get(trip,0.)+1.
            self.arrivals[trip,index]=row['arrival_s']
            self.reward_events.append(dict(trip_id=trip,stop_id=row['stop_id'],time_s=row['arrival_s'],reward=1.))
            if index+1==len(expected):
                terminated[trip]=True;self.finished.add(trip)
        self.stop_cursor=len(self.sim.stops);self.done=e.now>=self.sim.cutoff
        if self.extended and self.punctuality_reward:
            from terminal_control import overdue_seconds
            for move in e.moves[self.move_cursor:]:
                if move['label'].startswith('service:'):
                    trip,leg=move['label'][8:].rsplit(':',1)
                    self.departures[trip,int(leg)]=move['motion_start_s']
            self.move_cursor=len(e.moves)
            for trip in before:
                duty=self.duties[trip];rows=self.trip_stops(trip);epoch=duty['service_epoch_utc_s']
                penalty=0.
                for index,(a,b) in enumerate(zip(rows,rows[1:])):
                    penalty+=overdue_seconds(start,e.now,epoch+a.get('departure_s',a['arrival_s']),self.departures.get((trip,index)))
                    penalty+=overdue_seconds(start,e.now,epoch+b['arrival_s'],self.arrivals.get((trip,index)))
                rewards[trip]-=penalty/60.;self.punctuality_penalty+=penalty/60.
        after=self.observe()
        truncated={trip:self.done and not terminated.get(trip,False) for trip in before}
        return RLStep(after,rewards,terminated,truncated,e.now-start,self.done)


def collect(env,policy,max_steps=None):
    """Yield per-trip transitions; never bootstrap into a reused train's next trip.

    A caller-imposed collection limit pauses the physical state without ending
    an episode. Simulation cutoff is separately reported as truncation.
    """
    observations=env.observe() if env.sim is not None else env.reset()
    count=0
    while not env.done and (max_steps is None or count<max_steps):
        actions=policy(observations);step=env.step(actions)
        for trip,observation in observations.items():
            yield dict(trip_id=trip,observation=observation,action=actions[trip],reward=step.rewards[trip],
                       next_observation=step.observations.get(trip),terminated=step.terminated[trip],
                       truncated=step.truncated[trip],elapsed_s=step.elapsed_s)
        observations=step.observations;count+=1
