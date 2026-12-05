import pytest
from test_rl_environment import Railway
from rl_environment import TimedRLEnvironment


def environment(orders=(), terminal=False):
    from controlled_disruptions import ControlledStops
    class Example(Railway):
        def __init__(self):
            super().__init__()
            if terminal:self.engine.rolling.parts=set()
        def initialize(self):
            super().initialize()
            self.engine.controlled_stops=ControlledStops(self.engine,orders)
    env=TimedRLEnvironment(Example,control_version='punctuality_v3')
    env.reset()
    return env


def order(name,start,end):
    from controlled_disruptions import StopOrder
    return StopOrder(name,'vehicle',start,end)


@pytest.mark.parametrize('terminal',[False,True])
def test_stop_during_motion_brakes_and_recovers(terminal):
    env=environment([order('failure',7,42)],terminal)
    e=env.sim.engine
    env.step({'out':4})
    assert e.positions['vehicle'][1]>500 # braking distance, not instant stop
    assert env.observe()['out'].speed_m_s==0
    position=e.positions['vehicle']
    env.step({'out':4})
    assert e.positions['vehicle']==position
    env.step({'out':4})
    assert e.positions['vehicle'][1]>position[1]
    assert not e.audit()['occupancy_errors']
    assert not e.check_body_coverage(.5)['unprotected_body_samples']
    assert e.controlled_stops.history[0]['time_s']==7
    assert e.controlled_stops.history[-1]['time_s']==42


def test_overlapping_orders_clear_independently():
    env=environment([order('one',7,42),order('two',17,62)])
    for _ in range(3):env.step({'out':4})
    assert env.observe()['out'].speed_m_s==0
    assert env.sim.engine.controlled_stops.blocked('vehicle')
    env.step({'out':4})
    assert env.observe()['out'].speed_m_s>0


def test_fractional_event_times_are_not_rounded_to_motion_steps():
    env=environment([order('fractional',7.25,42.75)])
    for _ in range(3):env.step({'out':4})
    assert [r['time_s'] for r in env.sim.engine.controlled_stops.history]==[7.25,42.75]
    assert env.observe()['out'].speed_m_s>0


def test_adjacent_orders_have_no_departure_gap():
    env=environment([order('first',0,20),order('second',20,30)],True)
    env.step({'out':4})
    assert not env.sim.engine.moves
    assert env.sim.engine.controlled_stops.blocked('vehicle')
    env.step({'out':4})
    assert env.sim.engine.moves[0]['motion_start_s']==30


def test_start_at_boundary_and_clear_without_waiting_for_new_decision():
    env=environment([order('hold',0,10)],True)
    assert env.observe()['out'].current_speed_limit_m_s==0
    env.step({'out':4})
    assert env.sim.engine.moves[0]['motion_start_s']==10


def test_future_and_clearance_time_are_not_in_observation():
    a=environment([order('one',20,42)])
    b=environment([order('two',20,82)])
    plain=environment()
    assert a.observe()==b.observe()==plain.observe()
    a.step({'out':4});b.step({'out':4})
    assert a.observe()==b.observe()
    assert a.observe()['out'].current_speed_limit_m_s==0


@pytest.mark.parametrize('terminal',[False,True])
def test_recovery_does_not_clear_independent_emergency_stop(terminal):
    env=environment([order('one',7,42)],terminal)
    env.sim.engine.event(25,0,'emergency_stop','vehicle',{'instant':False})
    for _ in range(4):env.step({'out':4})
    assert env.observe()['out'].speed_m_s==0
    motion=env.sim.engine.service_motion if terminal else env.sim.engine.rolling
    assert motion.states['vehicle']['halted']


def test_empty_orders_do_not_change_nominal_motion():
    a=environment();b=TimedRLEnvironment(Railway,control_version='punctuality_v3');b.reset()
    for _ in range(10):
        actions={k:4 for k in a.observe()}
        assert a.step(actions)==b.step(actions)
    assert a.sim.engine.moves==b.sim.engine.moves


def test_missing_service_is_logged_not_silently_counted_as_disrupted():
    from controlled_disruptions import StopOrder
    env=environment([StopOrder('missing','no-such-train',7,42)])
    env.step({'out':4})
    assert env.sim.engine.controlled_stops.history[0]['status']=='not_applied'


@pytest.mark.parametrize('start,end',[(4,4),(5,4),(-1,4),(float('nan'),4),(0,float('inf'))])
def test_invalid_intervals_rejected(start,end):
    with pytest.raises(ValueError):order('invalid',start,end)


def test_duplicate_identifiers_rejected():
    with pytest.raises(ValueError):environment([order('same',1,3),order('same',2,4)])


def test_following_train_stops_safely_and_both_resume():
    from physical_core import Engine,Protection,Task
    from controlled_disruptions import ControlledStops,StopOrder
    e=Engine(Protection({'track':3000},{},length=150,margin=25,cell=25),0,rolling_parts={'track'})
    def program(name,a,b):
        yield Task('service:'+name+':0',[[dict(segments=[dict(part_id='track',
            from_m=a,to_m=b,length_m=b-a,speed_cap_m_s=20)])]],0)
    e.add('leader',program('leader',700,2000),'track',700)
    e.add('follower',program('follower',350,1500),'track',350)
    ControlledStops(e,[StopOrder('failure','leader',12,80)])
    e.run(70)
    assert e.rolling.states['leader']['speed']==0
    assert e.rolling.states['follower']['speed']==0
    assert e.positions['leader'][1]-e.positions['follower'][1]>=175
    e.run(240)
    assert e.completed=={'leader','follower'}
    assert not e.audit()['occupancy_errors']
    body=e.check_body_coverage(.5)
    assert not body['unprotected_body_samples'] and not body['motion_bounds_errors']
    assert e.rolling.minimum_slack>=-1e-4
