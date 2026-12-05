import statistics
import pytest
from test_rl_environment import Railway
from rl_environment import TimedRLEnvironment


def test_poisson_generation_repeatable_zero_and_piecewise_rates():
    from random_disruptions import entry_events
    assert entry_events([(0,3600,0)],'track',60,7)==[]
    a=entry_events([(0,3600,20),(3600,7200,0),(7200,10800,20)],'track',60,7)
    assert a==entry_events([(0,3600,20),(3600,7200,0),(7200,10800,20)],'track',60,7)
    assert all(0<=g.start_s<3600 or 7200<=g.start_s<10800 for g in a)
    assert all(g.end_s>g.start_s for g in a)


def test_poisson_counts_have_predeclared_mean_and_variance_tolerance():
    from random_disruptions import entry_events
    counts=[len(entry_events([(0,3600,8)],'track',60,seed)) for seed in range(1000)]
    assert 7.5<statistics.mean(counts)<8.5
    assert 6.5<statistics.pvariance(counts)<9.5


def test_ten_cars_one_mile_and_stopped_train():
    from random_disruptions import Mileage
    m=Mileage(seed=7,cars=10,mean_car_miles=None,repair_mean_s=60)
    assert m.travel('a',1609.344)==[]
    assert m.total['a']==pytest.approx(10)
    m.travel('a',0);assert m.total['a']==pytest.approx(10)


def test_thresholds_are_per_vehicle_not_clock_or_iteration_order():
    from random_disruptions import Mileage
    a=Mileage(7,8,100,60);b=Mileage(7,8,100,60)
    a.travel('x',20);a.travel('y',50)
    b.travel('y',50);b.travel('x',20)
    assert a.next_failure==b.next_failure
    assert a.travel('x',100000)==b.travel('x',100000)


def env_with(**settings):
    from random_disruptions import Disruptions
    env=TimedRLEnvironment(Railway,control_version='punctuality_v3');env.reset()
    Disruptions(env.sim.engine,**settings)
    return env


def test_entry_closure_blocks_departure_then_releases():
    from random_disruptions import EntryClosure
    env=env_with(gates=[EntryClosure('gate','track',0,25)])
    env.step({'out':4});assert not env.sim.engine.moves
    assert env.observe()['out'].current_speed_limit_m_s==0
    env.step({'out':4});assert env.sim.engine.moves[0]['motion_start_s']==25


def test_entry_closure_does_not_instantly_stop_committed_movement():
    from random_disruptions import EntryClosure
    env=env_with(gates=[EntryClosure('gate','track',7,25)])
    env.step({'out':4});assert env.observe()['out'].speed_m_s>0


def test_failure_brakes_and_recovers_without_resetting_mileage():
    env=env_with(seed=7,cars=8,mean_car_miles=1000,repair_mean_s=30)
    manager=env.sim.engine.disruptions
    manager.mileage.next_failure['vehicle']=.1
    env.step({'out':4});assert manager.failures
    event=manager.failures[0]
    assert 0<=event['overshoot_m']<=20.0001
    before=manager.mileage.total['vehicle']
    for _ in range(15):env.step({k:4 for k in env.observe()})
    assert manager.mileage.total['vehicle']>before
    assert not env.sim.engine.audit()['occupancy_errors']


def test_disabled_rates_reproduce_environment_without_disruptions():
    a=env_with();b=TimedRLEnvironment(Railway,control_version='punctuality_v3');b.reset()
    for _ in range(10):
        actions={k:4 for k in a.observe()}
        assert a.step(actions)==b.step(actions)


@pytest.mark.parametrize('rate',[-1,float('nan'),float('inf')])
def test_invalid_rates_rejected(rate):
    from random_disruptions import entry_events
    with pytest.raises(ValueError):entry_events([(0,3600,rate)],'track',60,7)


def test_empty_train_mileage_failure_is_interruptible_and_distance_is_conserved():
    from physical_core import Engine,Protection,Task
    from random_disruptions import Disruptions
    e=Engine(Protection({'track':3000},{}),0)
    def program():
        yield Task('empty_storage',[[dict(segments=[dict(part_id='track',from_m=500,to_m=1500,length_m=1000,speed_cap_m_s=20)])]],0)
    e.add('empty',program(),'track',500)
    d=Disruptions(e,seed=7,mean_car_miles=10000,repair_mean_s=10)
    d.mileage.next_failure['empty']=.1
    e.run(200)
    assert 'empty' in e.completed and len(d.failures)==1
    assert d.mileage.total['empty']==pytest.approx(1000*8/1609.344)
    assert not e.audit()['occupancy_errors']
    assert not e.check_body_coverage(.5)['unprotected_body_samples']


def test_overlapping_entry_closures_and_finish_period():
    from random_disruptions import EntryClosure
    env=env_with(gates=[EntryClosure('one','track',0,20),EntryClosure('two','track',10,30)])
    env.step({'out':4});assert not env.sim.engine.moves
    env.step({'out':4});assert env.sim.engine.moves[0]['motion_start_s']==30
    other=env_with(mean_car_miles=.1,incidents_until=0)
    other.step({'out':4})
    assert not other.sim.engine.disruptions.failures and other.observe()['out'].speed_m_s>0


def test_a_second_manager_cannot_silently_disable_active_failures():
    from controlled_disruptions import ControlledStops
    env=env_with()
    with pytest.raises(ValueError):ControlledStops(env.sim.engine,[])


def test_unannounced_closure_is_hidden_but_still_blocks_physical_departure():
    from random_disruptions import EntryClosure
    hidden=env_with(gates=[EntryClosure('gate','track',0,100,40)])
    clear=env_with()
    assert hidden.observe()==clear.observe()
    hidden.step({'out':4})
    assert not hidden.sim.engine.moves
    assert hidden.observe()['out'].current_speed_limit_m_s>0
    hidden.step({'out':4})
    assert hidden.observe()['out'].current_speed_limit_m_s==0
    assert not hidden.sim.engine.moves


def test_hidden_clearance_and_announcement_do_not_change_current_observation():
    from random_disruptions import EntryClosure
    a=env_with(gates=[EntryClosure('gate','track',0,100,40)])
    b=env_with(gates=[EntryClosure('gate','track',0,200,80)])
    assert a.observe()==b.observe()
    assert a.step({'out':4})==b.step({'out':4})


def test_announcement_delay_does_not_change_physical_random_draws():
    from random_disruptions import entry_events
    a=entry_events([(0,3600,8)],'track',60,7)
    b=entry_events([(0,3600,8)],'track',60,7,announcement_delay_s=45)
    assert [(g.start_s,g.end_s) for g in a]==[(g.start_s,g.end_s) for g in b]
    assert all(g.announcement_s==g.start_s+45 for g in b)
