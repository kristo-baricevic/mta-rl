import json
import pytest
import torch
from test_rl_environment import Railway
from rl_environment import TimedRLEnvironment
from apex_dqn import Learner,Config


def factory():
    from random_disruptions import Disruptions,EntryClosure
    env=TimedRLEnvironment(Railway,control_version='punctuality_v3');env.reset()
    Disruptions(env.sim.engine,gates=[EntryClosure('gate','track',20,65)],
        seed=7,mean_car_miles=1000)
    return env


def test_restart_preserves_active_closure_returns_and_next_update(tmp_path):
    from training_restart import Session
    learner=Learner(Config(seed=3,observation_version='punctuality_v3',batch_size=2,warmup=2))
    a=Session(factory(),learner,'fixture-v1',update_every=1)
    for _ in range(2):a.step({k:4 for k in a.env.observe()})
    a.save(tmp_path/'checkpoint')
    b=Session.restore(tmp_path/'checkpoint',factory,'fixture-v1')
    assert a.state_digest()==b.state_digest()
    for _ in range(10):
        actions={k:4 for k in a.env.observe()}
        assert a.step(actions)==b.step(actions)
    assert a.accepted==b.accepted and a.learner.updates==b.learner.updates>0
    assert all(torch.equal(v,b.learner.online.state_dict()[k]) for k,v in a.learner.online.state_dict().items())
    assert a.learner.rng.bit_generator.state==b.learner.rng.bit_generator.state


def test_incomplete_corrupt_and_wrong_identity_checkpoints_rejected(tmp_path):
    from training_restart import Session
    a=Session(factory(),Learner(Config(observation_version='punctuality_v3')),'fixture-v1')
    a.save(tmp_path/'saved')
    with pytest.raises(ValueError):Session.restore(tmp_path/'saved',factory,'other-inputs')
    (tmp_path/'saved/actions.json').write_text('[] changed')
    with pytest.raises(ValueError):Session.restore(tmp_path/'saved',factory,'fixture-v1')
    (tmp_path/'incomplete').mkdir()
    with pytest.raises(ValueError):Session.restore(tmp_path/'incomplete',factory,'fixture-v1')


def test_checkpoint_cannot_overwrite_an_existing_generation(tmp_path):
    from training_restart import Session
    a=Session(factory(),Learner(Config(observation_version='punctuality_v3')),'fixture-v1')
    a.save(tmp_path/'saved')
    with pytest.raises(FileExistsError):a.save(tmp_path/'saved')


def test_resume_at_midnight_keeps_active_closure_and_physical_train(tmp_path):
    from training_restart import Session
    from random_disruptions import Disruptions,EntryClosure
    def midnight_factory():
        class Shifted(Railway):
            def __init__(self):
                super().__init__();self.engine.now=self.engine.p.now=86360;self.cutoff+=86360
                for rows in self.duties.values():
                    for duty in rows:duty['service_epoch_utc_s']=86360
        env=TimedRLEnvironment(Shifted,control_version='punctuality_v3');env.reset()
        Disruptions(env.sim.engine,gates=[EntryClosure('overnight','track',86380,86500)])
        return env
    a=Session(midnight_factory(),Learner(Config(observation_version='punctuality_v3')),'midnight')
    for _ in range(2):a.step({k:4 for k in a.env.observe()})
    assert a.env.sim.engine.now==86400
    a.save(tmp_path/'midnight')
    b=Session.restore(tmp_path/'midnight',midnight_factory,'midnight')
    assert 'overnight' in b.env.sim.engine.disruptions.gates
    assert set(b.env.sim.engine.positions)=={'vehicle'}
    assert a.step({'out':4})==b.step({'out':4})
