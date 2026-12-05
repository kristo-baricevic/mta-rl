import sys
from pathlib import Path
import numpy as np
import pytest
import torch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from apex_dqn import Learner,Config,Replay,Example,ThreeStep,double_targets,encode
from rl_environment import Observation

def obs(time=0):return Observation('trip','train',time,0,100,0,2,1000000,0,False,(True,True,True,True,True))
def transition(i,reward=1,terminal=False,truncated=False,trip='trip'):
    return dict(trip_id=trip,observation=obs(i*20),action=4,reward=reward,
                next_observation=None if terminal else obs((i+1)*20),terminated=terminal,truncated=truncated,elapsed_s=20)

def test_three_step_arithmetic_and_terminal_flush():
    for terminal in [False,True]:
        builder=ThreeStep(.5);rows=[]
        for i,r in enumerate([1,2,3]):rows+=builder.add(transition(i,r,terminal and i==2))
        assert rows[0].reward==2.75
        assert rows[0].reward+rows[0].discount*4==(2.75 if terminal else 3.25)
        assert len(rows)==(3 if terminal else 1)
        if terminal:assert not builder.pending

def test_truncation_bootstraps_and_does_not_cross_trips():
    b=ThreeStep(.5)
    b.add(transition(0,1,trip='a'));b.add(transition(0,9,trip='b'))
    rows=b.add(transition(1,2,truncated=True,trip='a'))
    assert rows[0].reward==2 and rows[0].discount==.25
    assert set(b.pending)=={'b'}
    assert b.flush_cutoff()[0].reward==9

def test_fractional_interval_discount():
    b=ThreeStep(.81);t=transition(0,truncated=True);t['elapsed_s']=10
    assert b.add(t)[0].discount==pytest.approx(.9)

def test_double_dqn_selects_online_evaluates_target_and_masks():
    def online(x):return torch.tensor([[9.,8.]]).expand(len(x),-1)
    def target(x):return torch.tensor([[2.,100.]]).expand(len(x),-1)
    result=double_targets(torch.zeros(2),torch.ones(2),torch.zeros(2,7),torch.tensor([[True,True],[False,True]]),online,target)
    assert result.tolist()==[2,100]

def test_terminal_empty_mask_never_calls_network():
    def fail(x):raise AssertionError('Terminal next state evaluated.')
    assert double_targets(torch.tensor([3.]),torch.tensor([0.]),torch.zeros(1,7),torch.zeros(1,5,dtype=torch.bool),fail,fail).item()==3

def test_nonterminal_empty_mask_rejected():
    with pytest.raises(ValueError):double_targets(torch.zeros(1),torch.ones(1),torch.zeros(1,7),torch.zeros(1,5,dtype=torch.bool),None,None)

def example():return Example(encode(obs()),4,1.,np.zeros(7,dtype=np.float32),np.zeros(5,dtype=bool),0.)

def test_replay_probabilities_weights_and_stale_generations():
    r=Replay(2,1);r.add(example(),1);r.add(example(),3)
    assert r.probabilities()==pytest.approx([.25,.75])
    _,indices,generations,weights=r.sample(100,np.random.default_rng(1))
    assert np.isfinite(weights).all() and (weights>0).all() and (weights<=1).all()
    old=r.generations[0];r.add(example(),2);r.update([0],[old],[999])
    assert r.priorities[0]==2

def test_target_remains_fixed_until_copy():
    learner=Learner(Config(batch_size=2,warmup=2,target_every=2))
    for _ in range(2):learner.replay.add(example())
    old={k:v.clone() for k,v in learner.target.state_dict().items()}
    learner.train()
    assert all(torch.equal(v,old[k]) for k,v in learner.target.state_dict().items())
    assert any(not torch.equal(v,old[k]) for k,v in learner.online.state_dict().items())
    learner.train()
    assert all(torch.equal(v,learner.online.state_dict()[k]) for k,v in learner.target.state_dict().items())

def test_checkpoint_reproduces_next_update_and_pending_returns(tmp_path):
    a=Learner(Config(batch_size=2,warmup=2));a.add(transition(0))
    for _ in range(4):a.replay.add(example())
    a.train();path=tmp_path/'model.pt';a.save(path);b=Learner.load(path)
    assert list(b.returns.pending)==['trip']
    assert a.train()==b.train()
    assert all(torch.equal(v,b.online.state_dict()[k]) for k,v in a.online.state_dict().items())
    assert a.act({'trip':obs()},epsilon=1)==b.act({'trip':obs()},epsilon=1)

def test_exploration_obeys_mask():
    from dataclasses import replace
    learner=Learner();only=replace(obs(),action_mask=(False,False,False,False,True))
    for _ in range(50):assert learner.act({'trip':only},1)=={'trip':4}
