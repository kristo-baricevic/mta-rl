"""Explicit reproducible factories for spawned collectors and restart tests."""
from rl_environment import TimedRLEnvironment
from physical_core import Engine,Protection,Task


class MiniRailway:
    """Synthetic two-trip physical corridor, used only for fast integration tests."""
    def __init__(self):
        self.engine=Engine(Protection({'track':4000},{}),0,rolling_parts={'track'})
        self.cutoff=600;self.records={};self.stops=[]
        self.duties={'train':[dict(instance_id=k,source_trip_id=k,service_epoch_utc_s=0) for k in ('out','back')]}
        self.times={k:[dict(stop_id=f'{k}{i}',arrival_s=offset+100*i) for i in range(3)] for k,offset in [('out',0),('back',200)]}
    def initialize(self):
        def program():
            for trip,points in [('out',[500,1500,2500]),('back',[2500,1500,500])]:
                self.records[trip]=dict(vehicle_id='train',arrival_s=None)
                for i,(a,b) in enumerate(zip(points,points[1:])):
                    yield Task(f'service:{trip}:{i}',[[dict(segments=[dict(part_id='track',from_m=a,to_m=b,length_m=abs(b-a),speed_cap_m_s=20)])]],self.engine.now)
                    self.stops.append(dict(instance_id=trip,stop_id=f'{trip}{i+1}',arrival_s=self.engine.now))
                self.records[trip]['arrival_s']=self.engine.now
        self.engine.add('train',program(),'track',500)


def make_environment(spec,episode=0):
    if spec['kind']=='scenario_set':
        scenarios=spec['scenarios']
        if not scenarios:raise ValueError('No training scenarios')
        chosen=dict(scenarios[episode%len(scenarios)],observation_version=spec['observation_version'],
                    reward_mode=spec['reward_mode'])
        return make_environment(chosen,episode)
    passenger_builder=None
    if spec['kind']=='mini':factory=MiniRailway
    elif spec['kind']=='l':
        from run_physical_baseline import LBaseline
        if 'service_date' in spec:
            from calendar_scenarios import l_calendar_window
            factory=lambda:l_calendar_window(spec['service_date'],spec.get('hours',24))
        else:factory=lambda:LBaseline('calibrated_service',spec.get('hours',1))
    elif spec['kind']=='lg':
        from lg_planned import LGSimulation,passenger_factory
        if spec.get('observation_version')!='plan_v1':raise ValueError('L–G training requires plan_v1')
        factory=lambda:LGSimulation(spec['hours'])
        passenger_builder=passenger_factory(spec['passengers'])
    elif spec['kind']=='expanded':
        import pickle
        from pathlib import Path
        from planned_environment import PlannedEnvironment
        if spec.get('observation_version')!='plan_v1':raise ValueError('Expanded training requires plan_v1')
        if 'checkpoint' in spec:
            with Path(spec['checkpoint']).open('rb') as f:
                data=pickle.load(f)
            sim=data['sim'];passengers=data.get('passengers')
            if 'horizon_s' in spec:
                sim.cutoff=sim.engine.now+float(spec['horizon_s'])
                if 'end_offset_s' in spec:
                    sim.end=sim.engine.now+float(spec['end_offset_s'])
                else:
                    sim.end=min(getattr(sim,'end',sim.cutoff),sim.cutoff)
                if passengers is not None and getattr(passengers,'arrival_stream',None) is not None and hasattr(passengers.arrival_stream,'cap_end'):
                    removed=passengers.arrival_stream.cap_end(sim.end)
                    if removed:
                        passengers.state_counts['not_started']-=removed
                        passengers.scored_counts['not_started']=max(0,passengers.scored_counts['not_started']-removed)
            env=PlannedEnvironment(None,reward_mode=spec.get('reward_mode','stop'),part=spec.get('part',2))
            env.attach_checkpoint(sim,passengers,begin_scoring=spec.get('begin_scoring',True))
        else:
            from expanded_baseline import ExpandedBaseline
            from expanded_passengers import expanded_passenger_factory
            p_args=spec['paths']
            factory=lambda:ExpandedBaseline(Path(p_args['fleet']),Path(p_args['paths']),Path(p_args['timings']),
                Path(p_args['departures']),Path(p_args['storage']),spec.get('diagnostic_seconds'),
                arrivals=Path(p_args['arrivals']) if p_args.get('arrivals') else None,
                background=Path(p_args['background']) if p_args.get('background') else None)
            passenger_builder=expanded_passenger_factory(Path(p_args['passengers'])) if p_args.get('passengers') else None
            env=PlannedEnvironment(factory,passenger_factory=passenger_builder,reward_mode=spec.get('reward_mode','stop'),
                part=spec.get('part',2))
            env.reset()
        if spec.get('random_disruptions'):
            from random_disruptions import Disruptions,entry_events
            cfg=spec['random_disruptions'];seed=spec.get('seed',7)+episode
            incident_end=min(getattr(env.sim,'end',env.sim.cutoff),env.sim.cutoff)
            gates=entry_events([(env.sim.engine.now,incident_end,cfg['events_per_hour'])],cfg['part'],cfg['repair_mean_s'],seed,
                announcement_delay_s=cfg.get('announcement_delay_s',0)) if cfg.get('part') else ()
            Disruptions(env.sim.engine,gates,seed=seed,cars=cfg.get('cars',8),
                mean_car_miles=cfg.get('mean_car_miles'),repair_mean_s=cfg['repair_mean_s'],incidents_until=incident_end)
        return env
    else:raise ValueError('Unknown environment kind')
    if spec.get('observation_version')=='plan_v1':
        from planned_environment import PlannedEnvironment
        env=PlannedEnvironment(factory,passenger_factory=passenger_builder,reward_mode=spec.get('reward_mode','stop'),
            part=spec.get('part',1 if spec['kind']=='l' else 2))
    else:env=TimedRLEnvironment(factory,control_version='punctuality_v3')
    env.reset()
    if spec.get('random_disruptions'):
        from random_disruptions import Disruptions,entry_events
        cfg=spec['random_disruptions'];seed=spec.get('seed',7)+episode
        incident_end=getattr(env.sim,'end',env.sim.cutoff) if spec.get('observation_version')=='plan_v1' else env.sim.cutoff
        gates=entry_events([(env.sim.engine.now,incident_end,cfg['events_per_hour'])],cfg['part'],cfg['repair_mean_s'],seed,
            announcement_delay_s=cfg.get('announcement_delay_s',0))
        Disruptions(env.sim.engine,gates,seed=seed,cars=cfg.get('cars',8),
            mean_car_miles=cfg.get('mean_car_miles'),repair_mean_s=cfg['repair_mean_s'],incidents_until=incident_end)
    return env
