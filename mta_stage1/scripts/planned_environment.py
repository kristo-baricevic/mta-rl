"""Continuing physical-train episodes from the shared technical reference.

Uses the existing physical motion loop and APEX learner. Historical five-action
schemas remain readable; new plan_v1 policies have exactly three speed actions.
"""
from dataclasses import dataclass
import math
from rl_environment import TimedRLEnvironment, RLStep
from planning_observations import EXTRA_FEATURES, EXTRA_SCALES
from plan_neighborhood import FEATURES as NEIGHBOR_FEATURES,SCALES as NEIGHBOR_SCALES,neighborhood

SPEEDS=(0.,.5,1.)
TRANSFER_FIELDS=('waiting','walking','walk_remaining','connecting_delay','free_places','service','valid','train_present')
SERVICE_IDS={s:i+1 for i,s in enumerate(('L','G','A','C','E','F','M','J','Z','N','Q','R','W','1','2','3','4','5','6'))}
OWN_FIELDS=('active','onboard','holding_remaining','scenario_remaining','finish_period','assigned_service','waiting_here','walking_here','walk_remaining_here','free_places_here','next_departure_here')
FEATURES=('speed','remaining_distance','next_arrival_lateness','remaining_stops','ahead_distance','ready_in','locked')+EXTRA_FEATURES+OWN_FIELDS+tuple(
    f'transfer_{stop}_{slot}_{field}' for stop in range(3) for slot in range(8) for field in TRANSFER_FIELDS)+NEIGHBOR_FEATURES
SCALES=(20,2000,300,24,2000,300,1)+EXTRA_SCALES+(1,1000,120,93600,1,20,1000,1000,600,1000,1200)+(1000,1000,600,300,1000,20,1,1)*24+NEIGHBOR_SCALES


@dataclass(frozen=True)
class VehicleObservation:
    vehicle_id:str
    trip_id:str|None
    time_s:float
    active:bool
    speed_m_s:float
    action_mask:tuple
    values:tuple
    boarding_rate:float|None=None

    def vector(self):return self.values


class SharedReward:
    def __init__(self,fleet,mode='transfer',eta=1.,passenger_minute_cost=.1,unfinished_cost=1.):
        self.fleet=tuple(sorted(fleet));self.mode=mode;self.ended=False
        if not self.fleet or len(set(self.fleet))!=len(self.fleet):raise ValueError('Fixed nonempty fleet required')
        if mode not in ('transfer','stop','local_stop','local_transfer'):raise ValueError('Unknown reward mode')
        self.eta=eta;self.time_cost=passenger_minute_cost;self.unfinished_cost=unfinished_cost;self.history=[]

    def interval(self,stops,connections,person_seconds,unfinished,terminal):
        if self.ended:raise RuntimeError('Episode has ended')
        if any(not math.isfinite(x) or x<0 for x in (stops,connections,person_seconds,unfinished)):
            raise ValueError('Reward counts must be nonnegative and finite')
        cost=self.time_cost*person_seconds/60
        penalty=self.unfinished_cost*unfinished if terminal else 0.
        total=stops+(self.eta*connections-cost-penalty if self.mode=='transfer' else 0.)
        self.history.append(dict(stops=stops,connections=connections,passenger_minutes=person_seconds/60,
            unfinished_at_end=unfinished if terminal else 0,reward=total/len(self.fleet)))
        self.ended=terminal
        return {v:total/len(self.fleet) for v in self.fleet}


class PlannedEnvironment:
    observation_version='plan_v1'
    def __init__(self,simulator_factory,passenger_factory=None,reward_mode='stop',part=2):
        if part not in (1,2) or (part==1 and reward_mode!='stop'):raise ValueError('Part 1 uses individual stop rewards')
        self.part=part
        self.motion=TimedRLEnvironment(simulator_factory,control_version='punctuality_v3',
            punctuality_reward=False,passenger_factory=passenger_factory,service_only=True)
        self.reward_mode=reward_mode;self.sim=None;self.done=False

    def reset(self):
        self.motion.reset();self.sim=self.motion.sim;self.done=False
        from plan_warmup import warmup
        warmup(self.motion)
        return self._finish_reset()

    def attach_checkpoint(self,sim,passengers=None,*,begin_scoring=True):
        self.motion.attach_checkpoint(sim,passengers,begin_scoring=begin_scoring)
        self.sim=self.motion.sim;self.done=self.motion.done
        return self._finish_reset()

    def _finish_reset(self):
        bg=getattr(self.sim,'background_vehicles',())
        self.fleet=tuple(sorted(v for v in self.sim.engine.initial_positions if v not in bg))
        self.reward=SharedReward(self.fleet,self.reward_mode)
        self.holding={};self._passenger_totals=(0,0.)
        self._veh_successes={};self._veh_person_seconds={}
        if self.motion.passengers is not None:
            self._veh_successes=dict(getattr(self.motion.passengers,'vehicle_successes',{}))
            self._veh_person_seconds=dict(getattr(self.motion.passengers,'vehicle_person_seconds',{}))
        self.omitted_transfer_slots=0
        return self.observe()

    def observe(self):
        if self.sim is None:raise RuntimeError('Reset first')
        trips=self.motion.observe();by_vehicle={o.vehicle_id:o for o in trips.values()}
        result={};now=self.sim.engine.now;self.omitted_transfer_slots=0;self.neighborhood_omissions={}
        self.public_arrival_estimates={}
        self._public_transfer_cache={}
        self._service_stop_candidates={}
        bridge=self.motion.passengers
        if bridge:
            for trip,current in trips.items():
                route=bridge.trips[trip];next_index=self.motion.progress.get(trip,0)+1
                next_row=route[next_index]
                next_arrival=current.time_s+max(0.,current.ready_in_s)+current.remaining_m/max(current.current_speed_limit_m_s,.1)
                for later in route[next_index:]:
                    self.public_arrival_estimates[trip,later['stop_id']]=next_arrival+max(0.,later['arrival_s']-next_row['arrival_s'])
                svc=bridge.services.get(trip)
                key_rank=(current.remaining_m,current.trip_id)
                for rem in route[next_index-1:]:
                    sk=(svc,rem['stop_id'])
                    prev=self._service_stop_candidates.get(sk)
                    if prev is None or key_rank<(prev.remaining_m,prev.trip_id):
                        self._service_stop_candidates[sk]=current
        for vehicle in self.fleet:
            o=by_vehicle.get(vehicle)
            if o is None:
                values=(0.,)*(7+len(EXTRA_FEATURES))+(0.,0.,120.,max(0.,self.sim.cutoff-now),float(now>=getattr(self.sim,'end',self.sim.cutoff)),0.,0.,0.,0.,0.,0.)+(0.,)*(192+len(NEIGHBOR_FEATURES))
                result[vehicle]=VehicleObservation(vehicle,None,now,False,0.,(True,False,False),values)
            else:
                remaining=max(0.,120.-self.holding.get((vehicle,o.trip_id,self.motion.progress.get(o.trip_id,0)),0.))
                mask=(o.action_mask[0],o.action_mask[2],o.action_mask[4])
                if remaining==0 and o.at_station and o.ready_in_s<=0 and o.physical_exit_clear:mask=(False,mask[1],mask[2])
                load=self.motion.passengers.onboard(vehicle) if self.motion.passengers else 0
                own,slots=self.passenger_features(o,trips)
                nearby,omitted=neighborhood(self,o);self.neighborhood_omissions[vehicle]=omitted
                service=self.motion.passengers.services[o.trip_id] if self.motion.passengers else 'L' if hasattr(self.sim,'profile') else None
                rate=None
                if bridge:
                    stop=bridge.trips[o.trip_id][self.motion.progress.get(o.trip_id,0)]['stop_id']
                    rate=bridge.rate_at_stop('boarding',o.trip_id,stop)
                result[vehicle]=VehicleObservation(vehicle,o.trip_id,now,True,o.speed_m_s,mask,o.vector()+
                    (1.,load,remaining,max(0.,self.sim.cutoff-now),float(now>=getattr(self.sim,'end',self.sim.cutoff)),SERVICE_IDS.get(service,0))+own+slots+nearby,boarding_rate=rate)
        return {o.trip_id:o for o in result.values() if o.active} if self.part==1 else result

    def _cached_public_transfers(self,bridge,platform,service,estimates):
        key=(platform,service)
        res=self._public_transfer_cache.get(key)
        if res is None:
            res=bridge.public_transfers(platform,service,estimates)
            self._public_transfer_cache[key]=res
        return res

    def passenger_features(self,o,trips):
        bridge=self.motion.passengers
        if bridge is None:return (0.,)*5,(0.,)*192
        rows=self.motion.trip_stops(o.trip_id)
        index=self.motion.progress.get(o.trip_id,0);stop=rows[index]['stop_id'];service=bridge.services[o.trip_id]
        estimates=self.public_arrival_estimates
        public=self._cached_public_transfers(bridge,stop,service,estimates)
        # The historical field name "walking" denotes all observed passengers
        # approaching a connection, including those still on the incoming train.
        own=(public['waiting'],public['in_transit'],public['estimated_walk_remaining_s'],max(0,bridge.capacity_for(o.vehicle_id)-bridge.onboard(o.vehicle_id)),
             bridge.next_departure(stop,service,o.time_s))
        links=bridge.transfer_links
        stops=[r['stop_id'] for r in rows[index:] if r['stop_id'] in links]
        values=[]
        for stop in stops[:3]:
            connections=sorted(links[stop]);self.omitted_transfer_slots+=max(0,len(connections)-8)
            for other_service,platform in connections[:8]:
                p=self._cached_public_transfers(bridge,platform,other_service,estimates)
                candidate=self._service_stop_candidates.get((other_service,platform))
                values.extend((p['waiting'],p['in_transit'],p['estimated_walk_remaining_s'],
                    candidate.next_stop_lateness_s if candidate else 0.,
                    bridge.capacity_for(candidate.vehicle_id)-bridge.onboard(candidate.vehicle_id) if candidate else 0.,
                    SERVICE_IDS[other_service],1.,float(candidate is not None)))
            values.extend((0.,)*8*(8-min(8,len(connections))))
        values.extend((0.,)*8*8*(3-min(3,len(stops))))
        return own,tuple(values)

    def step(self,actions):
        if self.done:raise RuntimeError('Episode has ended')
        before=self.observe()
        if set(actions)!=set(before):raise ValueError('One action per physical vehicle required')
        for v,a in actions.items():
            if type(a) is not int or not 0<=a<3 or not before[v].action_mask[a]:raise ValueError('Action outside plan mask')
        current=self.motion.observe()
        # Keep the historical adapter's action IDs private to this translation.
        trip_actions={trip:(0,2,4)[actions[trip if self.part==1 else o.vehicle_id]] for trip,o in current.items()}
        cursor=len(self.motion.reward_events)
        step=self.motion.step(trip_actions)
        for trip,o in current.items():
            if actions[trip if self.part==1 else o.vehicle_id]==0 and o.at_station and o.ready_in_s<=0 and o.physical_exit_clear:
                key=(o.vehicle_id,trip,self.motion.progress.get(trip,0))
                self.holding[key]=self.holding.get(key,0.)+step.elapsed_s
        self.done=step.done
        if self.part==1:
            return RLStep({} if self.done else self.observe(),{t:step.rewards[t] for t in before},
                {t:self.done or step.terminated[t] for t in before},{t:False for t in before},step.elapsed_s,self.done)
        if self.reward_mode in ('local_stop','local_transfer'):
            stops_by_v={}
            for ev in self.motion.reward_events[cursor:]:
                vid=self.motion.duties[ev['trip_id']]['vehicle_id']
                stops_by_v[vid]=stops_by_v.get(vid,0.)+ev['reward']
            if self.reward_mode=='local_stop' or self.motion.passengers is None:
                rewards={v:stops_by_v.get(v,0.) for v in self.fleet}
            else:
                pax=self.motion.passengers
                cur_succ=pax.vehicle_successes
                cur_psec=pax.vehicle_person_seconds
                eta=self.reward.eta;tcost=self.reward.time_cost
                rewards={}
                for v in self.fleet:
                    ds=cur_succ.get(v,0)-self._veh_successes.get(v,0)
                    dp=cur_psec.get(v,0.)-self._veh_person_seconds.get(v,0.)
                    rewards[v]=stops_by_v.get(v,0.)+eta*ds-tcost*(dp/60.)
                self._veh_successes=dict(cur_succ)
                self._veh_person_seconds=dict(cur_psec)
            return RLStep({} if self.done else self.observe(),rewards,{v:self.done for v in self.fleet},
                          {v:False for v in self.fleet},step.elapsed_s,self.done)
        connections=seconds=unfinished=0
        if self.motion.passengers:
            stats=self.motion.passengers.summary()
            connections=stats['successful_connections']-self._passenger_totals[0]
            seconds=stats['person_seconds']-self._passenger_totals[1]
            unfinished=stats['unfinished_passengers']
            self._passenger_totals=(stats['successful_connections'],stats['person_seconds'])
        rewards=self.reward.interval(len(self.motion.reward_events)-cursor,connections,seconds,unfinished,self.done)
        return RLStep({} if self.done else self.observe(),rewards,{v:self.done for v in self.fleet},
                      {v:False for v in self.fleet},step.elapsed_s,self.done)

    def __getattr__(self,name):
        # Existing restart/digest code uses the shared motion accounting.
        if name=='motion':raise AttributeError(name)
        return getattr(self.motion,name)
