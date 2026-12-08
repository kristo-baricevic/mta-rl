"""Reset/step wrapper over the existing engine's native event ordering.

A step dispatches requests, then advances one native event/motion interval.
Service speed decisions occur before a movement starts, not every 20 seconds
in motion. Rewards, holding actions and fixed-interval RL decisions are later work.
"""
from dataclasses import dataclass
from pathlib import Path
import inspect,json,hashlib,math
from physical_core import Motion
from controller_interface import DecisionBatch,TrainObservation,PathObservation,SpeedOption,ActionBatch

@dataclass(frozen=True)
class StepResult:
    decisions:DecisionBatch
    done:bool

class RailEnvironment:
    def __init__(self,profile='calibrated_service',hours=24,step_s=1.,simulator_factory=None,passenger_factory=None):
        self.profile=profile;self.hours=hours;self.step_s=step_s
        self.factory=simulator_factory;self.sim=None;self.generation=0;self.sequence=0;self.done=False
        self.passenger_factory=passenger_factory;self.passengers=None
    def reset(self):
        from run_physical_baseline import LBaseline
        self.sim=self.factory() if self.factory else LBaseline(self.profile,self.hours,self.step_s)
        if self.passenger_factory:
            sig=inspect.signature(self.passenger_factory)
            self.passengers=self.passenger_factory(self.sim) if len(sig.parameters)>=1 else self.passenger_factory()
        else:self.passengers=None
        if self.passengers:self.passengers.bind(self.sim)
        self.sim.initialize();self.generation+=1;self.sequence=0;self.done=False
        if self.passengers:
            if hasattr(self.passengers,'request'):self.passengers.advance(self.sim.engine.now,before_decision=True)
            else:self.passengers.advance(self.sim.engine.now)
        self._durations={};self._batch=None;self.action_trace=[];self._last_actions={}
        return self.decisions()
    def decisions(self):
        if self.sim is None:raise RuntimeError('Call reset before reading decisions.')
        if self._batch is not None:return self._batch
        engine=self.sim.engine;trains=[]
        if not self.done:
            for vehicle,(task,_) in sorted(engine.pending.items()):
                if task.earliest>engine.now+1e-8 or not task.label.startswith('service:'):continue
                paths=[]
                for phases in task.alternatives:
                    key=tuple((p.get('pause_before_s',0),tuple((s['part_id'],s['from_m'],s['to_m'],s['length_m'],s['speed_cap_m_s']) for s in p['segments'])) for p in phases)
                    key=(engine.kinematics(vehicle),key)
                    if key not in self._durations:
                        fractions=(.25,.5,.75,1.) if len(phases)==1 else (1.,)
                        self._durations[key]=tuple(SpeedOption(f,sum(p.get('pause_before_s',0)+engine.motion_for(vehicle,[dict(s,speed_cap_m_s=s['speed_cap_m_s']*f) for s in p['segments']]).duration for p in phases)) for f in fractions)
                    paths.append(PathObservation(self._durations[key],bool(task.pace_to_target and len(phases)==1)))
                part,position=engine.positions[vehicle]
                trains.append(TrainObservation(vehicle,task.label,part,position,task.earliest,task.target,tuple(paths)))
        self._batch=DecisionBatch((self.generation,self.sequence),engine.now,tuple(trains))
        return self._batch
    def step(self,actions):
        if self.sim is None:raise RuntimeError('Call reset before step.')
        if self.done:raise RuntimeError('Episode finished; call reset to start another.')
        batch=self.decisions()
        if not isinstance(actions,ActionBatch) or actions.decision_id!=batch.decision_id:raise ValueError('Actions belong to a different decision or reset.')
        ids=[a.vehicle_id for a in actions.actions]
        if len(set(ids))!=len(ids) or set(ids)!={t.vehicle_id for t in batch.trains}:raise ValueError('Supply exactly one action per observed train.')
        requested={a.vehicle_id:a.speed_fractions for a in actions.actions}
        for train in batch.trains:
            fractions=requested[train.vehicle_id]
            if len(fractions)!=len(train.paths):raise ValueError('Supply one speed fraction per prescribed path option.')
            for fraction,path in zip(fractions,train.paths):
                if isinstance(fraction,bool) or not isinstance(fraction,(int,float)) or not math.isfinite(fraction) or fraction not in {s.fraction for s in path.speeds}:raise ValueError('Invalid speed fraction.')
        # Validate the complete batch before any state change; all observations
        # share the same time. Physical dispatch still resolves conflicts.
        for train in batch.trains:
            key=(train.vehicle_id,train.movement_id);value=requested[train.vehicle_id]
            if self._last_actions.get(key)!=value:
                self.action_trace.append(dict(time_s=batch.time_s,vehicle_id=train.vehicle_id,movement_id=train.movement_id,speed_fractions=value))
                self._last_actions[key]=value
        engine=self.sim.engine;engine.started=True
        is_journey=self.passengers is not None and hasattr(self.passengers,'request')
        if is_journey:
            for train in batch.trains:
                if any(f>0 for f in requested[train.vehicle_id]):
                    trip=train.movement_id[8:].rsplit(':',1)[0]
                    self.passengers.request(trip,engine.now)
            self.passengers.advance(engine.now)
        before={v:t.label for v,(t,_) in engine.pending.items()} if self.passengers else None
        engine.dispatch(requested)
        if self.passengers:self.passengers.dispatched(before)
        # Legacy Engine.run dispatches once at the cutoff too. Preserve it.
        if engine.now>=self.sim.cutoff:self.done=True
        else:
            if is_journey:
                engine.advance_once(self.sim.cutoff)
                self.passengers.advance(engine.now,before_decision=True)
            else:
                engine.advance_once(self.passengers.next_time(self.sim.cutoff) if self.passengers else self.sim.cutoff)
                if self.passengers:self.passengers.advance(engine.now)
        self.sequence+=1;self._batch=None
        return StepResult(self.decisions(),self.done)
    def run(self,controller):
        if self.sim is None:self.reset()
        while not self.done:self.step(controller.act(self.decisions()))
        return self.decisions()
    def export(self,output_dir):
        if not self.done:raise RuntimeError('Finish the simulation before exporting results.')
        out=Path(output_dir)
        if out.exists():raise FileExistsError(f'Refusing to overwrite {out}')
        summary=self.sim.save_results(out)
        (out/'controller_actions.json').write_text(json.dumps(self.action_trace,indent=2)+'\n')
        if self.passengers:self.passengers.export(out/'passengers.json')
        scripts=Path(__file__).parent
        hashes={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in [Path(__file__),scripts/'controller_interface.py']}
        if self.passengers:
            names=['journey_passengers.py'] if hasattr(self.passengers,'request') else ['passengers.py','live_passengers.py']
            hashes.update({name:hashlib.sha256((scripts/name).read_bytes()).hexdigest() for name in names})
        (out/'controller_interface.json').write_text(json.dumps(dict(schema_version=1,decision_timing='native event boundaries, pending passenger movements only',steps=self.sequence,sha256=hashes),indent=2)+'\n')
        return summary
