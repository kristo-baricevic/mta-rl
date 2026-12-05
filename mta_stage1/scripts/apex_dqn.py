"""Single-process APEX-style DQN components; distributed actors are later work."""
from collections import defaultdict,deque
from dataclasses import dataclass,asdict
from pathlib import Path
import hashlib,json
from functools import lru_cache
import numpy as np
import torch
from torch import nn

FEATURES=('speed','remaining_distance','next_arrival_lateness','remaining_stops','ahead_distance','ready_in','locked')
SCALES=np.array([20,2000,300,24,2000,300,1],dtype=np.float32)
SCHEMA=hashlib.sha256(json.dumps(dict(features=FEATURES,scales=SCALES.tolist(),clip=10,actions=[0,.25,.5,.75,1])).encode()).hexdigest()

@lru_cache(maxsize=2)
def observation_spec(version='legacy'):
    if version=='legacy':return FEATURES,SCALES,SCHEMA
    if version=='plan_v1':
        from planned_environment import FEATURES as features,SCALES as scales,SPEEDS
        scales=np.asarray(scales,dtype=np.float32)
        schema=hashlib.sha256(json.dumps(dict(version=version,features=features,scales=scales.tolist(),clip=10,actions=SPEEDS)).encode()).hexdigest()
        return features,scales,schema
    if version=='transfer_v1':
        features=('approaching_count','estimated_walk_remaining','waiting_count','aboard_count','free_places',
                  'next_departure_in','boarding_rate','departure_lateness','receiving_is_L')
        scales=np.array([10,80,10,100,100,1200,1,80,1],dtype=np.float32)
        schema=hashlib.sha256(json.dumps(dict(version=version,features=features,scales=scales.tolist(),
                                            clip=10,hold_seconds=[0,20,40,60,80])).encode()).hexdigest()
        return features,scales,schema
    if version!='punctuality_v3':raise ValueError('Unknown observation version')
    from planning_observations import EXTRA_FEATURES,EXTRA_SCALES
    features=FEATURES+EXTRA_FEATURES;scales=np.array(tuple(SCALES)+EXTRA_SCALES,dtype=np.float32)
    schema=hashlib.sha256(json.dumps(dict(version=version,features=features,scales=scales.tolist(),clip=10,actions=[0,.25,.5,.75,1])).encode()).hexdigest()
    return features,scales,schema

def encode(observation,version='legacy'):
    features,scales,_=observation_spec(version)
    values=np.asarray(observation.vector(),dtype=np.float32)
    if values.shape!=(len(features),) or not np.isfinite(values).all():raise ValueError('Invalid observation for version '+version)
    return np.clip(values/scales,-10,10)

@dataclass
class Example:
    observation:np.ndarray
    action:int
    reward:float
    next_observation:np.ndarray
    next_mask:np.ndarray
    discount:float

class ThreeStep:
    def __init__(self,gamma=.99,n=3,observation_version='legacy'):
        if not 0<gamma<=1 or n<1:raise ValueError('Invalid return settings.')
        self.gamma=gamma;self.n=n;self.pending=defaultdict(deque)
        self.observation_version=observation_version
    def _first(self,queue):
        reward=0.;discount=1.
        for row in list(queue)[:self.n]:
            reward+=discount*row['reward']
            discount*=self.gamma**(row['elapsed_s']/20.)
            if row['terminated']:discount=0.;break
        end=row;first=queue[0];next_obs=end['next_observation']
        if discount and next_obs is None:raise ValueError('Missing bootstrap observation.')
        version=getattr(self,'observation_version','legacy') # Old trusted checkpoints remain readable.
        state=encode(first['observation'],version)
        return Example(state,first['action'],reward,
                       encode(next_obs,version) if next_obs is not None else np.zeros_like(state),
                       np.asarray(next_obs.action_mask,dtype=bool) if next_obs is not None else np.zeros(len(first['observation'].action_mask),dtype=bool),discount)
    def add(self,transition):
        key=transition['trip_id'];queue=self.pending[key]
        if queue and queue[-1]['next_observation']!=transition['observation']:
            raise ValueError('Nonconsecutive transitions in a trip.')
        queue.append(transition);result=[]
        if len(queue)>=self.n:result.append(self._first(queue));queue.popleft()
        if transition['terminated'] or transition['truncated']:
            while queue:result.append(self._first(queue));queue.popleft()
            del self.pending[key]
        return result
    def flush_cutoff(self):
        """End a collection segment with real-state bootstrap, not terminal zero."""
        result=[]
        for key in sorted(self.pending):
            queue=self.pending[key]
            while queue:result.append(self._first(queue));queue.popleft()
        self.pending.clear();return result

class Replay:
    def __init__(self,capacity=10000,alpha=.6):
        if capacity<1 or not 0<=alpha<=1:raise ValueError('Invalid replay configuration.')
        self.capacity=capacity;self.alpha=alpha;self.rows=[];self.priorities=np.zeros(capacity);self.generations=np.zeros(capacity,dtype=np.int64);self.cursor=0
    def add(self,row,priority=None):
        priority=max(self.priorities.max(),1.) if priority is None else priority
        if not np.isfinite(priority) or priority<=0:raise ValueError('Positive finite priority required.')
        slot=self.cursor
        if len(self.rows)<self.capacity:self.rows.append(row)
        else:self.rows[slot]=row
        self.generations[slot]+=1;self.priorities[slot]=priority;self.cursor=(slot+1)%self.capacity
    def probabilities(self):
        if not self.rows:raise ValueError('Replay is empty.')
        weights=self.priorities[:len(self.rows)]**self.alpha
        return weights/weights.sum()
    def sample(self,count,rng,beta=.4):
        if not 0<=beta<=1:raise ValueError('Invalid importance exponent.')
        p=self.probabilities();indices=rng.choice(len(p),count,p=p)
        weights=(len(p)*p[indices])**(-beta)
        weights/=(len(p)*p.min())**(-beta)
        return [self.rows[i] for i in indices],indices,self.generations[indices].copy(),weights.astype(np.float32)
    def update(self,indices,generations,errors):
        # Repeated samples use the largest error; stale ring-buffer entries do not change.
        updates={}
        for i,g,error in zip(indices,generations,errors):
            if not np.isfinite(error):raise ValueError('Nonfinite prediction error.')
            if self.generations[i]==g:updates[i]=max(updates.get(i,0),abs(float(error))+1e-6)
        for i,priority in updates.items():self.priorities[i]=priority

class DuelingQ(nn.Module):
    def __init__(self,input_size=7,action_count=5,hidden_size=64):
        super().__init__()
        self.features=nn.Sequential(nn.Linear(input_size,hidden_size),nn.ReLU(),nn.Linear(hidden_size,hidden_size),nn.ReLU())
        self.value=nn.Linear(hidden_size,1);self.advantage=nn.Linear(hidden_size,action_count)
    def forward(self,x):
        z=self.features(x);a=self.advantage(z)
        return self.value(z)+a-a.mean(dim=-1,keepdim=True)

def double_targets(rewards,discounts,next_states,masks,online,target):
    result=rewards.clone();active=discounts>0
    if active.any():
        if not masks[active].any(dim=1).all():raise ValueError('Nonterminal state has no allowed action.')
        with torch.no_grad():
            selected=online(next_states[active]).masked_fill(~masks[active],-torch.inf).argmax(dim=1)
            values=target(next_states[active]).gather(1,selected[:,None]).squeeze(1)
            result[active]+=discounts[active]*values
    return result

@dataclass
class Config:
    seed:int=7
    learning_rate:float=.001
    gamma:float=.99
    capacity:int=10000
    batch_size:int=32
    warmup:int=64
    target_every:int=100
    alpha:float=.6
    beta:float=.4
    observation_version:str='legacy'
    hidden_size:int=64
    squared_loss:bool=False
    planned_training:bool=False

    @classmethod
    def planned(cls,seed=7):
        return cls(seed=seed,learning_rate=.0001,gamma=2**(-20/1200),capacity=100000,
            batch_size=256,warmup=256,target_every=2000,alpha=.6,beta=.4,
            observation_version='plan_v1',hidden_size=256,squared_loss=True,planned_training=True)

class Learner:
    def __init__(self,config=None):
        self.config=config or Config();c=self.config
        if c.target_every<1 or c.batch_size<1 or c.warmup<c.batch_size:raise ValueError('Invalid learning configuration.')
        torch.set_num_threads(1);torch.manual_seed(c.seed)
        input_size=len(observation_spec(c.observation_version)[0])
        count=3 if c.observation_version=='plan_v1' else 5
        self.rng=np.random.default_rng(c.seed);self.online=DuelingQ(input_size,count,c.hidden_size);self.target=DuelingQ(input_size,count,c.hidden_size)
        self.target.load_state_dict(self.online.state_dict());self.target.requires_grad_(False)
        self.optimizer=torch.optim.Adam(self.online.parameters(),lr=c.learning_rate)
        self.replay=Replay(c.capacity,c.alpha);self.returns=ThreeStep(c.gamma,observation_version=c.observation_version)
        self.updates=0;self.examples=0
    def act(self,observations,epsilon=0.):
        if not 0<=epsilon<=1:raise ValueError('Invalid exploration probability.')
        if not observations:return {}
        keys=sorted(observations)
        with torch.no_grad():q=self.online(torch.tensor(np.stack([encode(observations[k],self.config.observation_version) for k in keys]))).numpy()
        result={}
        for k,values in zip(keys,q):
            if len(observations[k].action_mask)!=len(values):raise ValueError('Observation/action schema mismatch')
            allowed=np.flatnonzero(observations[k].action_mask)
            if not len(allowed):raise ValueError('No allowed action.')
            result[k]=int(self.rng.choice(allowed) if self.rng.random()<epsilon else allowed[np.argmax(values[allowed])])
        return result
    def add(self,transition):
        rows=self.returns.add(transition)
        priorities=transition.get('initial_priorities',[None]*len(rows))
        if len(priorities)!=len(rows):raise ValueError('Actor priority/return mismatch')
        for row,priority in zip(rows,priorities):self.replay.add(row,priority);self.examples+=1
    def flush(self):
        for row in self.returns.flush_cutoff():self.replay.add(row);self.examples+=1
    def train(self):
        c=self.config
        if len(self.replay.rows)<c.warmup:return None
        rows,indices,generations,weights=self.replay.sample(c.batch_size,self.rng,c.beta)
        tensor=lambda values:torch.tensor(np.asarray(values))
        states=tensor([r.observation for r in rows]);actions=tensor([r.action for r in rows]).long()
        targets=double_targets(tensor([r.reward for r in rows]).float(),tensor([r.discount for r in rows]).float(),
                               tensor([r.next_observation for r in rows]),tensor([r.next_mask for r in rows]),self.online,self.target)
        predictions=self.online(states).gather(1,actions[:,None]).squeeze(1)
        errors=targets-predictions
        losses=errors.square() if c.squared_loss else nn.functional.smooth_l1_loss(predictions,targets,reduction='none')
        loss=(losses*torch.tensor(weights)).mean()
        if not torch.isfinite(loss):raise ValueError('Nonfinite loss.')
        self.optimizer.zero_grad();loss.backward();nn.utils.clip_grad_norm_(self.online.parameters(),10.);self.optimizer.step()
        self.replay.update(indices,generations,errors.detach().numpy());self.updates+=1
        if self.updates%c.target_every==0:self.target.load_state_dict(self.online.state_dict())
        return float(loss.detach())
    def save(self,path):
        path=Path(path);temporary=path.with_suffix('.tmp')
        torch.save(dict(schema=observation_spec(self.config.observation_version)[2],config=asdict(self.config),online=self.online.state_dict(),target=self.target.state_dict(),
                        optimizer=self.optimizer.state_dict(),replay=self.replay,returns=self.returns,updates=self.updates,
                        examples=self.examples,rng=self.rng.bit_generator.state,torch_rng=torch.get_rng_state()),temporary)
        temporary.replace(path)
    @classmethod
    def load(cls,path,expected_observation_version=None):
        # Trusted local checkpoints only: replay objects require Python deserialization.
        state=torch.load(path,map_location='cpu',weights_only=False)
        config=Config(**state['config'])
        if expected_observation_version is not None and config.observation_version!=expected_observation_version:
            raise ValueError('Checkpoint observation version mismatch.')
        if state['schema']!=observation_spec(config.observation_version)[2]:raise ValueError('Checkpoint observation/action schema mismatch.')
        result=cls(config)
        result.online.load_state_dict(state['online']);result.target.load_state_dict(state['target'])
        result.optimizer.load_state_dict(state['optimizer']);result.replay=state['replay'];result.returns=state['returns']
        result.updates=state['updates'];result.examples=state['examples'];result.rng.bit_generator.state=state['rng']
        torch.set_rng_state(state['torch_rng']);return result
