import pickle
import sys
from pathlib import Path
import pytest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))


def child(log,value):
    log.append(('child',value))
    reply=yield value
    return reply+1


def program(log):
    for i in range(4):
        if i==1:continue
        value=yield from child(log,i)
        log.append(('reply',value))
        if i==2:break
    yield ('finished',len(log))


def test_saved_continuation_does_not_repeat_program_side_effects():
    from task_continuation import Continuation
    log=[];p=Continuation.from_generator(program(log))
    assert p.send(None)==0
    assert p.send(10)==2
    copy=pickle.loads(pickle.dumps(p))
    assert p.send(20)==copy.send(20)==('finished',4)
    with pytest.raises(StopIteration):copy.send(None)
    assert log==[('child',0),('reply',11),('child',2),('reply',21)]


def test_direct_environment_restore_never_calls_factory_or_steps(tmp_path,monkeypatch):
    from collector_environment import make_environment
    from training_restart import Session
    from apex_dqn import Learner,Config
    env=make_environment(dict(kind='mini',observation_version='plan_v1'))
    session=Session(env,Learner(Config.planned()),'direct')
    for _ in range(4):session.step({v:2 if o.active else 0 for v,o in env.observe().items()})
    session.save(tmp_path/'saved')
    def forbidden():raise AssertionError('Restore reran the scenario factory')
    from planned_environment import PlannedEnvironment
    original=PlannedEnvironment.step
    monkeypatch.setattr(PlannedEnvironment,'step',lambda *a:pytest.fail('Restore replayed actions'))
    restored=Session.restore(tmp_path/'saved',forbidden,'direct')
    monkeypatch.setattr(PlannedEnvironment,'step',original)
    assert session.state_digest()==restored.state_digest()
    while not env.done:
        actions={v:2 if o.active else 0 for v,o in env.observe().items()}
        assert session.step(actions)==restored.step(actions)


def test_direct_snapshot_preserves_failure_braking_and_random_streams():
    from collector_environment import make_environment
    from random_disruptions import Disruptions,EntryClosure
    from training_restart import physical_digest
    env=make_environment(dict(kind='mini',observation_version='plan_v1'))
    manager=Disruptions(env.sim.engine,[EntryClosure('later','track',200,260)],
        seed=19,cars=8,mean_car_miles=1000,repair_mean_s=30)
    manager.mileage.next_failure['train']=.1
    env.step({v:2 if o.active else 0 for v,o in env.observe().items()})
    assert manager.failures
    restored=pickle.loads(pickle.dumps(env))
    assert physical_digest(env)==physical_digest(restored)
    while not env.done:
        actions={v:2 if o.active else 0 for v,o in env.observe().items()}
        assert env.step(actions)==restored.step(actions)
        assert physical_digest(env)==physical_digest(restored)
    assert not env.sim.engine.audit()['occupancy_errors']
