import sys
from pathlib import Path
import pytest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))

def test_profile_updates_current_limit_and_distance_after_boundary():
    from planning_observations import speed_profile
    segments=[dict(length_m=100,speed_cap_m_s=20),dict(length_m=50,speed_cap_m_s=5),dict(length_m=200,speed_cap_m_s=15)]
    assert speed_profile(segments,40)==(20,((5,60),(15,110)))
    assert speed_profile(segments,110)==(5,((15,40),))
    assert speed_profile(segments,200)==(15,())

def test_v3_departure_information_and_unfilled_slots():
    from test_rl_environment import Railway
    from rl_environment import TimedRLEnvironment
    env=TimedRLEnvironment(Railway,control_version='punctuality_v3');o=env.reset()['out']
    assert o.current_speed_limit_m_s==20 and o.upcoming_speed_limits==()
    assert o.at_station and o.departure_lateness_s==0
    env.step({'out':0});o=env.observe()['out']
    assert o.at_station and o.departure_lateness_s==20
    env.step({'out':4});assert not env.observe()['out'].at_station

def test_versioned_model_replay_and_checkpoint(tmp_path):
    from test_rl_environment import Railway
    from rl_environment import TimedRLEnvironment,collect
    from apex_dqn import Learner,Config,encode
    env=TimedRLEnvironment(Railway,control_version='punctuality_v3');obs=env.reset()
    model=Learner(Config(observation_version='punctuality_v3',batch_size=2,warmup=2))
    for row in collect(env,lambda observations:{k:4 for k in observations},max_steps=8):model.add(row)
    model.flush();assert model.train() is not None
    assert model.replay.rows[0].observation.shape==encode(obs['out'],'punctuality_v3').shape
    path=tmp_path/'v3.pt';model.save(path)
    restored=Learner.load(path,expected_observation_version='punctuality_v3')
    assert restored.act(obs)==model.act(obs)
    with pytest.raises(ValueError,match='version'):
        Learner.load(path,expected_observation_version='legacy')
    with pytest.raises(ValueError):encode(obs['out'])

def test_reverse_geometry_uses_forward_path_distances_and_overflow_fails():
    from planning_observations import speed_profile,MAX_CHANGES
    segments=[dict(from_m=900,to_m=800,length_m=100,speed_cap_m_s=20),
              dict(from_m=800,to_m=600,length_m=200,speed_cap_m_s=5)]
    assert speed_profile(segments,30)==(20,((5,70),))
    too_many=[dict(length_m=10,speed_cap_m_s=5+i) for i in range(MAX_CHANGES+2)]
    with pytest.raises(ValueError,match='capacity'):speed_profile(too_many,0)

def test_observation_does_not_mutate_dispatch_or_reveal_future_event():
    from test_rl_environment import Railway
    from rl_environment import TimedRLEnvironment
    env=TimedRLEnvironment(Railway,control_version='punctuality_v3');before=env.reset()
    e=env.sim.engine
    e.event(99999,0,'emergency_stop','vehicle',dict(instant=True))
    state=(e.serial,list(e.events),dict(e.p.owner),list(e.moves),dict(e.pending))
    assert env.observe()==before and env.observe()==before
    assert state==(e.serial,list(e.events),dict(e.p.owner),list(e.moves),dict(e.pending))

def test_same_actions_produce_identical_physics_and_rewards_with_v2_and_v3():
    from test_rl_environment import Railway
    from rl_environment import TimedRLEnvironment
    a=TimedRLEnvironment(Railway,control_version='punctuality_v2')
    b=TimedRLEnvironment(Railway,control_version='punctuality_v3')
    a.reset();b.reset()
    for i in range(30):
        actions={k:([0,4,2,4][i%4]) for k in a.observe()}
        left,right=a.step(actions),b.step(actions)
        assert left.rewards==right.rewards and left.terminated==right.terminated
        assert a.sim.engine.positions==b.sim.engine.positions
    assert a.sim.stops==b.sim.stops

def test_preferred_pending_route_is_flagged_as_provisional():
    from test_rl_environment import Railway
    from physical_core import Task
    from rl_environment import TimedRLEnvironment
    class Alternatives(Railway):
        def initialize(self):
            def program():
                self.records['out']=dict(vehicle_id='vehicle',arrival_s=None)
                alternatives=[[dict(segments=[dict(part_id='track',from_m=500,to_m=1500,length_m=1000,speed_cap_m_s=cap)])] for cap in [20,5]]
                yield Task('service:out:0',alternatives,0,target=300,preferred_choice=1)
            self.engine.add('vehicle',program(),'track',500)
    env=TimedRLEnvironment(Alternatives,control_version='punctuality_v3');o=env.reset()['out']
    assert o.route_provisional and o.current_speed_limit_m_s==5
    assert o.arrival_target_lateness_s==-300
    env.step({'out':4});o=env.observe()['out']
    assert not o.route_provisional and o.current_speed_limit_m_s==5

def test_protected_distance_reacts_to_current_blocker():
    from test_rl_environment import Railway
    from rl_environment import TimedRLEnvironment
    env=TimedRLEnvironment(Railway,control_version='punctuality_v3');before=env.reset()['out']
    e=env.sim.engine;e.p.park('blocker','track',1200)
    after=env.observe()['out']
    assert 0<=after.protected_distance_m<before.protected_distance_m

def test_legacy_checkpoint_cannot_be_used_as_v3(tmp_path):
    from apex_dqn import Learner
    path=tmp_path/'old.pt';Learner().save(path)
    with pytest.raises(ValueError,match='version'):
        Learner.load(path,expected_observation_version='punctuality_v3')

def test_blocked_preferred_route_does_not_hide_a_clear_alternative():
    from test_rl_environment import Railway
    from physical_core import Task
    from rl_environment import TimedRLEnvironment
    class Alternatives(Railway):
        def initialize(self):
            def program():
                self.records['out']=dict(vehicle_id='vehicle',arrival_s=None)
                alternatives=[[dict(segments=[dict(part_id='track',from_m=500,to_m=end,length_m=end-500,speed_cap_m_s=20)])] for end in [1000,1500]]
                yield Task('service:out:0',alternatives,0,target=300,preferred_choice=1)
            self.engine.add('vehicle',program(),'track',500)
            self.engine.p.park('blocker','track',1500)
    env=TimedRLEnvironment(Alternatives,control_version='punctuality_v3');o=env.reset()['out']
    assert o.route_provisional and not o.physical_exit_clear
    assert o.any_physical_exit_clear


def test_moving_terminal_clearance_ignores_released_track_behind():
    from test_rl_environment import Railway
    from rl_environment import TimedRLEnvironment
    class TerminalRailway(Railway):
        def __init__(self):
            super().__init__();self.engine.rolling.parts=set()
    env=TimedRLEnvironment(TerminalRailway,control_version='punctuality_v3');env.reset()
    env.step({'out':4})
    e=env.sim.engine;s=e.service_motion.states['vehicle']
    assert env.observe()['out'].physical_exit_clear
    behind={r for r,(enter,leave) in s['route'].spans.items() if leave<s['x'] and r not in e.p.owner}
    assert behind
    e.p.acquire('following-train',behind)
    observation=env.observe()['out']
    assert observation.physical_exit_clear and observation.any_physical_exit_clear
