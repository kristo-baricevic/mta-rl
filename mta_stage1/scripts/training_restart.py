"""Atomic trusted-local learner and simulation checkpoints.

Planned environments save suspended train tasks and physical/passenger state
directly. Legacy format-one checkpoints retain action replay for compatibility.
The caller supplies an identity covering code, inputs, and settings. Only load
checkpoints from trusted local sources: their pickle payloads are executable.
"""
from pathlib import Path
from dataclasses import asdict,is_dataclass
import hashlib,json,os,time,pickle
from apex_dqn import Learner


def plain(value):
    if is_dataclass(value):return plain(asdict(value))
    if isinstance(value,dict):return {str(k):plain(v) for k,v in value.items()}
    if isinstance(value,(tuple,list)):return [plain(v) for v in value]
    if isinstance(value,set):return sorted(plain(v) for v in value)
    return value


def digest(value):
    return hashlib.sha256(json.dumps(plain(value),sort_keys=True,allow_nan=False).encode()).hexdigest()


def physical_digest(env):
    e=env.sim.engine;d=getattr(e,'disruptions',None)
    state=dict(now=e.now,positions=e.positions,owners=e.p.owner,events=e.events,
        pending={v:(t.label,t.earliest,age) for v,(t,age) in e.pending.items()},
        observations=env.observe(),stops=env.sim.stops,records=env.sim.records,
        progress=env.progress,departures=env.departures,arrivals=env.arrivals)
    if d:
        state['disruptions']=dict(active=d.active,gates=d.gates,history=d.history,
            failures=d.failures,total=d.mileage.total,next_failure=d.mileage.next_failure,
            streams={str(k):v.getstate() for k,v in d.mileage.streams.items()})
    if getattr(env,'observation_version',None)=='plan_v1':
        state['holding']=plain(env.holding)
        state['reward_history']=env.reward.history
        if env.motion.passengers:state['passengers']=env.motion.passengers.snapshot()
    return digest(state)


class Session:
    def __init__(self,env,learner,identity,update_every=4):
        if update_every<1:raise ValueError('Positive update interval required')
        self.env=env;self.learner=learner;self.identity=identity;self.update_every=update_every
        self.actions=[];self.accepted=0;self.restore_seconds=0.

    def state_digest(self):return physical_digest(self.env)

    def step(self,actions):
        before=self.env.observe();step=self.env.step(actions)
        for trip,observation in before.items():
            self.learner.add(dict(trip_id=trip,observation=observation,action=actions[trip],
                reward=step.rewards[trip],next_observation=step.observations.get(trip),
                terminated=step.terminated[trip],truncated=step.truncated[trip],elapsed_s=step.elapsed_s))
            self.accepted+=1
            if self.learner.config.planned_training:
                if self.accepted>5000 and (self.accepted-5000)%256==0:self.learner.train()
            elif self.accepted%self.update_every==0:self.learner.train()
        self.actions.append(dict(actions=dict(actions),result_sha256=digest(step)))
        return step

    def save(self,path):
        path=Path(path)
        if path.exists():raise FileExistsError(path)
        temporary=path.with_name(path.name+'.incomplete')
        temporary.mkdir(parents=True,exist_ok=False)
        self.learner.save(temporary/'learner.pt')
        (temporary/'actions.json').write_text(json.dumps(self.actions))
        direct=getattr(self.env.sim.engine,'serializable_programs',False)
        names=['learner.pt','actions.json']
        if direct:
            (temporary/'simulation.pkl').write_bytes(pickle.dumps(self.env,protocol=pickle.HIGHEST_PROTOCOL));names.append('simulation.pkl')
        metadata=dict(format=2 if direct else 1,identity=self.identity,accepted=self.accepted,
            update_every=self.update_every,state_sha256=self.state_digest(),
            files={name:hashlib.sha256((temporary/name).read_bytes()).hexdigest() for name in names})
        (temporary/'COMPLETE.json').write_text(json.dumps(metadata,indent=2))
        # Flush contents before publishing the directory-level completion marker.
        for file in temporary.iterdir():
            with file.open('rb') as f:os.fsync(f.fileno())
        temporary.rename(path)

    @classmethod
    def restore(cls,path,factory,identity):
        path=Path(path);marker=path/'COMPLETE.json'
        if not marker.exists():raise ValueError('Incomplete checkpoint')
        metadata=json.loads(marker.read_text())
        if metadata['format'] not in (1,2) or metadata['identity']!=identity:raise ValueError('Checkpoint code/input identity differs')
        for name,expected in metadata['files'].items():
            if hashlib.sha256((path/name).read_bytes()).hexdigest()!=expected:raise ValueError('Checkpoint checksum differs')
        start=time.monotonic();actions=json.loads((path/'actions.json').read_text())
        if metadata['format']==2:env=pickle.loads((path/'simulation.pkl').read_bytes())
        else:
            env=factory()
            for entry in actions:
                result=env.step(entry['actions'])
                if digest(result)!=entry['result_sha256']:raise ValueError('Environment replay differs')
        if physical_digest(env)!=metadata['state_sha256']:raise ValueError('Restored physical state differs')
        result=cls(env,Learner.load(path/'learner.pt'),identity,metadata['update_every'])
        result.actions=actions;result.accepted=metadata['accepted'];result.restore_seconds=time.monotonic()-start
        return result
