"""Bounded spawned collectors with one learner and coordinated checkpoints.

Only the parent trains. Every batch has an actor/job identity; duplicate batches
are idempotent, and quotas are reserved before dispatch. Checkpoints are taken
with no messages in flight. Planned workers restore saved simulation state,
including pending unsent transitions. Older checkpoints retain action replay.
AsyncTrainer accepts batches independently; Trainer preserves the old round
collector for compatibility with earlier development artifacts.
"""
from pathlib import Path
from collections import deque
import os,time,json,hashlib,multiprocessing,traceback,resource,threading,pickle
import torch
from apex_dqn import Learner,Config,ThreeStep,double_targets
from collector_environment import make_environment
from training_restart import physical_digest,digest
from multiprocessing.connection import wait


def worker(connection,index,spec,seed,snapshot=None):
    try:
        policy=Learner(Config(**spec['learner_config']) if 'learner_config' in spec else
                       Config(seed=seed,observation_version=spec.get('observation_version','punctuality_v3')))
        episode=0;buffer=deque();journal=[];simulated=0.
        planned=spec.get('planned_training',False)
        active_only=bool(spec.get('active_only_transitions',False))
        refresh_interval=int(spec.get('refresh_ticks',1000))
        if refresh_interval<1:raise ValueError('Positive refresh_ticks required')
        ticks=0;model_version=None;refresh_tick=-refresh_interval
        priority_returns=ThreeStep(policy.config.gamma,observation_version=policy.config.observation_version)
        if snapshot:episode=snapshot['episode']
        env=pickle.loads(snapshot['simulation']) if snapshot and snapshot.get('simulation') is not None else make_environment(spec,episode)
        if snapshot:
            if snapshot.get('simulation') is None:
                for actions in snapshot['journal']:env.step(actions)
            if physical_digest(env)!=snapshot['state_digest']:raise ValueError('Restored worker state differs')
            journal=snapshot['journal'];buffer=deque(snapshot['buffer']);simulated=snapshot['simulated_s']
            policy.rng.bit_generator.state=snapshot['rng']
            if planned:
                ticks=snapshot['ticks'];model_version=snapshot['model_version'];refresh_tick=snapshot['refresh_tick']
                policy.online.load_state_dict({k:torch.from_numpy(v) for k,v in snapshot['online'].items()})
                policy.target.load_state_dict({k:torch.from_numpy(v) for k,v in snapshot['target'].items()})
                priority_returns=snapshot['priority_returns']
        while True:
            command=connection.recv()
            if command['kind']=='close':break
            if command['kind']=='snapshot':
                connection.send(dict(episode=episode,buffer=list(buffer),journal=journal,
                    simulated_s=simulated,rng=policy.rng.bit_generator.state,state_digest=physical_digest(env),
                    ticks=ticks,model_version=model_version,refresh_tick=refresh_tick,
                    online={k:v.detach().numpy().copy() for k,v in policy.online.state_dict().items()},
                    target={k:v.detach().numpy().copy() for k,v in policy.target.state_dict().items()},priority_returns=priority_returns,
                    simulation=pickle.dumps(env,protocol=pickle.HIGHEST_PROTOCOL) if getattr(env.sim.engine,'serializable_programs',False) else None))
                continue
            if command['kind']!='collect':raise ValueError('Unknown worker command')
            if not planned or ticks-refresh_tick>=refresh_interval:
                policy.online.load_state_dict({k:torch.from_numpy(v) for k,v in command['weights'].items()})
                if planned:policy.target.load_state_dict({k:torch.from_numpy(v) for k,v in command['target_weights'].items()})
                model_version=command['version'];refresh_tick=ticks
            while len(buffer)<command['quota']:
                if env.done:
                    episode+=1;env=make_environment(spec,episode);journal=[]
                if planned and ticks-refresh_tick>=refresh_interval:
                    policy.online.load_state_dict({k:torch.from_numpy(v) for k,v in command['weights'].items()})
                    policy.target.load_state_dict({k:torch.from_numpy(v) for k,v in command['target_weights'].items()})
                    model_version=command['version'];refresh_tick=ticks
                before=env.observe();actions=policy.act(before,command['epsilon']);step=env.step(actions)
                if not getattr(env.sim.engine,'serializable_programs',False):journal.append(actions)
                simulated+=step.elapsed_s;ticks+=1
                for trip,o in before.items():
                    if active_only and not getattr(o,'active',True):continue
                    next_o=step.observations.get(trip)
                    ended_local=active_only and next_o is not None and not getattr(next_o,'active',True)
                    row=dict(trip_id=f'{index}/{episode}/{trip}',observation=o,action=actions[trip],
                        reward=step.rewards[trip],next_observation=None if ended_local else next_o,
                        terminated=step.terminated[trip] or ended_local,truncated=step.truncated[trip],elapsed_s=step.elapsed_s,
                        policy_version=model_version)
                    if planned:
                        examples=priority_returns.add(row);priorities=[]
                        for example in examples:
                            with torch.no_grad():
                                target=double_targets(torch.tensor([example.reward]),torch.tensor([example.discount]),
                                    torch.from_numpy(example.next_observation[None]),torch.from_numpy(example.next_mask[None]),
                                    policy.online,policy.target)[0]
                                prediction=policy.online(torch.from_numpy(example.observation[None]))[0,example.action]
                            priorities.append(abs(float(target-prediction))+1e-6)
                        row['initial_priorities']=priorities
                    buffer.append(row)
            rows=[buffer.popleft() for _ in range(command['quota'])]
            connection.send(dict(id=command['id'],worker=index,pid=os.getpid(),rows=rows,
                requested_version=command['version'],buffered=len(buffer),simulated_s=simulated,
                peak_rss_bytes=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss))
    except BaseException:
        try:connection.send({'error':traceback.format_exc()})
        except (BrokenPipeError,EOFError):pass
    finally:connection.close()


class Trainer:
    def __init__(self,learner,workers=1,spec=None,batch_size=256,timeout=120,seed=101,snapshots=None):
        if workers not in (1,2,4) or batch_size<1:raise ValueError('Invalid collector settings')
        self.learner=learner;self.workers=workers;self.spec=spec or {'kind':'l','hours':1}
        if self.spec.get('observation_version','punctuality_v3')!=learner.config.observation_version:
            raise ValueError('Collector and learner schemas differ')
        if learner.config.planned_training and (not self.spec.get('planned_training') or self.spec.get('training_budget',0)<=5000):
            raise ValueError('Plan learner requires the declared collection/update allowance')
        self.batch_size=batch_size;self.timeout=timeout;self.seed=seed;self.pid=os.getpid()
        self.accepted=0;self.seen={};self.jobs=[0]*workers;self.last_batches=[];self.failed=False
        self.wait_seconds=0.;self.learning_seconds=0.;self.processes=[];self.connections=[]
        context=multiprocessing.get_context('spawn')
        for i in range(workers):
            from dataclasses import asdict
            parent,child=context.Pipe();actor_spec=dict(self.spec,seed=seed+i,learner_config=dict(asdict(learner.config),seed=seed+i))
            process=context.Process(target=worker,args=(child,i,actor_spec,seed+i,snapshots[i] if snapshots else None))
            process.start();child.close();self.processes.append(process);self.connections.append(parent)

    def receive(self,i):
        try:
            if not self.connections[i].poll(self.timeout):raise RuntimeError(f'Collector {i} timed out')
            row=self.connections[i].recv()
        except (EOFError,ConnectionError,OSError) as error:raise RuntimeError(f'Collector {i} failed') from error
        if 'error' in row:raise RuntimeError(f"Collector {i}: {row['error']}")
        return row

    def round(self,remaining,epsilon=.05):
        if self.failed:raise RuntimeError('Restore a checkpoint after collector failure')
        try:return self._round(remaining,epsilon)
        except BaseException:
            self.failed=True
            raise

    def _round(self,remaining,epsilon):
        weights={k:v.detach().cpu().numpy().copy() for k,v in self.learner.online.state_dict().items()}
        waiting=[];start=time.monotonic()
        try:
            for i in range(self.workers):
                quota=min(self.batch_size,remaining)
                if not quota:break
                identifier=f'{i}:{self.jobs[i]}';self.jobs[i]+=1;remaining-=quota
                self.connections[i].send(dict(kind='collect',weights=weights,version=self.learner.updates,
                    target_weights={k:v.detach().cpu().numpy().copy() for k,v in self.learner.target.state_dict().items()},
                    epsilon=({1:(.1,),2:(.05,.3),4:(.02,.05,.1,.3)}[self.workers][i]
                             if self.spec.get('planned_training') else epsilon),quota=quota,id=identifier));waiting.append((i,identifier,quota))
        except (ConnectionError,OSError) as error:raise RuntimeError('Collector unavailable') from error
        batches=[]
        for i,identifier,quota in waiting:
            row=self.receive(i)
            if row['id']!=identifier or row['worker']!=i or len(row['rows'])!=quota:raise RuntimeError('Invalid collector batch')
            batches.append(row)
        self.wait_seconds+=time.monotonic()-start
        # Do not accept half a round if a collector failed.
        self.last_batches=batches
        for row in batches:self.accept(row)

    def accept(self,batch):
        key=batch['id'];checksum=digest(batch['rows'])
        if key in self.seen:
            if self.seen[key]!=checksum:raise ValueError('Duplicate batch has different contents')
            return 0
        start=time.monotonic()
        for row in batch['rows']:
            self.learner.add(row);self.accepted+=1
            if self.spec.get('planned_training'):
                budget=self.spec['training_budget']
                self.learner.config.beta=.4+.6*min(1.,self.accepted/budget)
                if self.accepted>5000 and (self.accepted-5000)%256==0:self.learner.train()
            elif self.accepted%4==0:self.learner.train()
        self.seen[key]=checksum;self.learning_seconds+=time.monotonic()-start
        return len(batch['rows'])

    def run_to(self,budget,epsilon=.05):
        if budget<self.accepted:raise ValueError('Budget already exceeded')
        while self.accepted<budget:self.round(budget-self.accepted,epsilon)

    def save(self,path,identity):
        if self.failed:raise RuntimeError('Cannot checkpoint a failed collection round')
        path=Path(path)
        if path.exists():raise FileExistsError(path)
        for c in self.connections:c.send({'kind':'snapshot'})
        snapshots=[self.receive(i) for i in range(self.workers)]
        temp=path.with_name(path.name+'.incomplete');temp.mkdir(parents=True,exist_ok=False)
        self.learner.save(temp/'learner.pt')
        torch.save(self.checkpoint_state(snapshots),temp/'collectors.pt')
        marker=dict(identity=identity,files={n:hashlib.sha256((temp/n).read_bytes()).hexdigest() for n in ('learner.pt','collectors.pt')})
        (temp/'COMPLETE.json').write_text(json.dumps(marker,indent=2))
        for file in temp.iterdir():
            with file.open('rb') as f:os.fsync(f.fileno())
        temp.rename(path)

    def checkpoint_state(self,snapshots):
        return dict(snapshots=snapshots,workers=self.workers,spec=self.spec,seed=self.seed,
            batch_size=self.batch_size,accepted=self.accepted,seen=self.seen,jobs=self.jobs,
            mode='synchronous',timeout=self.timeout)

    @classmethod
    def restore(cls,path,identity):
        path=Path(path)
        if not (path/'COMPLETE.json').exists():raise ValueError('Incomplete distributed checkpoint')
        meta=json.loads((path/'COMPLETE.json').read_text())
        if meta['identity']!=identity:raise ValueError('Checkpoint inputs/code changed')
        for name,expected in meta['files'].items():
            if hashlib.sha256((path/name).read_bytes()).hexdigest()!=expected:raise ValueError('Checkpoint checksum differs')
        state=torch.load(path/'collectors.pt',weights_only=False)
        expected='asynchronous' if issubclass(cls,AsyncTrainer) else 'synchronous'
        if state.get('mode','synchronous')!=expected:raise ValueError('Checkpoint collection mode differs')
        result=cls(Learner.load(path/'learner.pt'),workers=state['workers'],spec=state['spec'],
            batch_size=state['batch_size'],seed=state['seed'],snapshots=state['snapshots'],timeout=state.get('timeout',120))
        result.accepted=state['accepted'];result.seen=state['seen'];result.jobs=state['jobs']
        result.restore_metadata(state)
        return result

    def restore_metadata(self,state):pass

    def close(self):
        for c in self.connections:
            try:c.send({'kind':'close'})
            except (ConnectionError,OSError):pass
        for p in self.processes:
            p.join(timeout=3)
            if p.is_alive():p.terminate();p.join()
        for c in self.connections:c.close()

    def __enter__(self):return self
    def __exit__(self,*args):self.close()


class AsyncTrainer(Trainer):
    """Independent bounded collectors overlapping one central learner.

    Workers receive their next job before training on the returned batch. This
    intentionally permits older policy weights, tracked on every transition.
    There is no all-worker barrier except when saving or exhausting the budget.
    """
    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs)
        self.inflight={};self.budget=0;self.epsilon=.05;self.next_ready=0
        self.batches_accepted=0;self.max_policy_lag=0;self._io_threads=[]

    def _healthy(self):
        if self.failed:raise RuntimeError('Restore a checkpoint after collector failure')
        if any(not p.is_alive() for p in self.processes):
            self.failed=True;raise RuntimeError('Collector unavailable')

    def _io(self,function,*args):
        # poll() alone cannot bound a partial message or a blocked write.
        # Only this thread accesses its pipe; the caller joins before reuse.
        result=[];errors=[]
        def execute():
            try:result.append(function(*args))
            except BaseException as error:errors.append(str(error))
        thread=threading.Thread(target=execute,daemon=True);thread.start();thread.join(self.timeout)
        if thread.is_alive():
            self._io_threads.append(thread)
            raise RuntimeError('Collector communication timed out')
        if errors:raise RuntimeError('Collector communication failed: '+errors[0])
        return result[0]

    def receive(self,i):
        return self._io(super().receive,i)

    def _fill(self,extra_reserved=0):
        remaining=self.budget-self.accepted-extra_reserved-sum(j['quota'] for j in self.inflight.values())
        weights=None
        for i in range(self.workers):
            if i in self.inflight or remaining<=0:continue
            if weights is None:weights={k:v.detach().cpu().numpy().copy() for k,v in self.learner.online.state_dict().items()}
            quota=min(self.batch_size,remaining);remaining-=quota
            identifier=f'{i}:{self.jobs[i]}';self.jobs[i]+=1
            self._io(self.connections[i].send,dict(kind='collect',weights=weights,version=self.learner.updates,
                target_weights={k:v.detach().cpu().numpy().copy() for k,v in self.learner.target.state_dict().items()},
                epsilon=({1:(.1,),2:(.05,.3),4:(.02,.05,.1,.3)}[self.workers][i]
                         if self.spec.get('planned_training') else self.epsilon),quota=quota,id=identifier))
            self.inflight[i]=dict(id=identifier,quota=quota,sent=time.monotonic())

    def start(self,budget,epsilon=None):
        self._healthy()
        if epsilon is None:epsilon=self.epsilon
        if type(budget) is not int or budget<self.accepted+sum(j['quota'] for j in self.inflight.values()):
            raise ValueError('Budget is below accepted or reserved work')
        if not 0<=epsilon<=1:raise ValueError('Invalid exploration probability')
        self.budget=budget;self.epsilon=epsilon
        try:self._fill()
        except BaseException:self.failed=True;raise

    def _step(self,refill):
        self._healthy()
        if not self.inflight:return None
        start=time.monotonic()
        if any(start-j['sent']>self.timeout and not self.connections[i].poll()
               for i,j in self.inflight.items()):raise RuntimeError('Collector timed out')
        timeout=max(0,min(j['sent']+self.timeout-start for j in self.inflight.values()))
        ready=wait([self.connections[i] for i in self.inflight],timeout=timeout)
        if not ready:raise RuntimeError('Collector timed out')
        # Fair selection among simultaneously ready workers, never wait for a
        # particular worker when another one has delivered a batch.
        order=sorted(self.inflight,key=lambda i:(i-self.next_ready)%self.workers)
        i=next(i for i in order if self.connections[i] in ready);job=self.inflight[i]
        row=self.receive(i)
        if row['id']!=job['id'] or row['worker']!=i or len(row['rows'])!=job['quota']:
            raise RuntimeError('Invalid collector batch')
        self.inflight.pop(i);self.next_ready=(i+1)%self.workers
        self.wait_seconds+=time.monotonic()-start
        if refill:self._fill(extra_reserved=len(row['rows']))
        self.max_policy_lag=max(self.max_policy_lag,max(self.learner.updates-r['policy_version'] for r in row['rows']))
        self.accept(row);self.last_batches=[row];self.batches_accepted+=1
        return row

    def step(self):
        try:
            self._healthy();self._fill()
            return self._step(refill=True)
        except BaseException:self.failed=True;raise

    def run_to(self,budget,epsilon=None):
        self.start(budget,epsilon)
        while self.accepted<budget:self.step()
        assert not self.inflight

    def pause(self):
        try:
            self._healthy()
            while self.inflight:self._step(refill=False)
        except BaseException:self.failed=True;raise

    def save(self,path,identity):
        self._healthy()
        if Path(path).exists():raise FileExistsError(path)
        self.pause()
        try:super().save(path,identity)
        except BaseException:self.failed=True;raise

    def checkpoint_state(self,snapshots):
        state=super().checkpoint_state(snapshots)
        state.update(mode='asynchronous',budget=self.budget,epsilon=self.epsilon,
            next_ready=self.next_ready,batches_accepted=self.batches_accepted,max_policy_lag=self.max_policy_lag)
        return state

    def restore_metadata(self,state):
        self.budget=state['budget'];self.epsilon=state['epsilon'];self.next_ready=state['next_ready']
        self.batches_accepted=state['batches_accepted'];self.max_policy_lag=state['max_policy_lag']

    def close(self):
        if self.failed or self.inflight:
            # A worker may be blocked writing its result; do not try to send
            # another command down that pipe before terminating it.
            for p in self.processes:
                if p.is_alive():p.terminate()
            for p in self.processes:
                p.join(timeout=3)
                if p.is_alive():p.kill();p.join()
            for thread in self._io_threads:thread.join(timeout=3)
            for c in self.connections:c.close()
        else:super().close()
