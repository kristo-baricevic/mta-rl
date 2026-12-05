"""Connecting services must not silently inherit the L train's dimensions."""
import sys
from pathlib import Path
import pytest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))


def test_mixed_lengths_protect_each_whole_train_during_following():
    from physical_core import Engine,Protection,Task
    p=Protection({'track':4000},{},vehicle_lengths={'short':100,'long':200})
    e=Engine(p,0,rolling_parts={'track'})
    def program(start,end):
        yield Task('service',[[dict(segments=[dict(part_id='track',from_m=start,to_m=end,length_m=end-start,speed_cap_m_s=20)])]],0)
    e.add('long',program(1000,3000),'track',1000)
    e.add('short',program(500,2500),'track',500)
    assert e.pending_routes['long'][0][0].length==200
    assert e.pending_routes['short'][0][0].length==100
    e.run(300)
    assert e.completed=={'short','long'}
    assert not e.audit()['occupancy_errors']
    assert not e.check_body_coverage(.5)['unprotected_body_samples']
    assert len(p.parked('track',3000,vehicle='long'))>len(p.parked('track',2500,vehicle='short'))


def test_missing_expanded_vehicle_length_is_rejected():
    from physical_core import Protection
    p=Protection({'track':4000},{},vehicle_lengths={'known':100})
    with pytest.raises(ValueError,match='length'):p.park('missing','track',500)


def test_l_storage_check_supplies_its_vehicle_in_a_mixed_fleet():
    from types import SimpleNamespace
    from physical_core import Protection
    from run_physical_baseline import LBaseline
    sim=LBaseline.__new__(LBaseline)
    sim.engine=SimpleNamespace(p=Protection({'yard':1000},{},vehicle_lengths={'L':150,'other':200}))
    sim.slots=[dict(part_id='yard',centre_m=500)]
    assert sim.can_park('L')
    sim.engine.p.park('other','yard',500)
    assert not sim.can_park('L')


def test_different_passenger_capacities_preserve_people_denied_boarding():
    from test_journey_passengers import setup
    b=setup(count=3,capacity={'a':3,'b':1,'c':3})
    b.stop('a','origin',0,0);b.advance(3);b.request('a',3);b.depart('a',3)
    b.arrive('a','transfer',20);b.advance(33)
    b.stop('b','platform',33,33);b.advance(34);b.request('b',34);b.depart('b',34)
    assert b.onboard('b')==1
    b.stop('c','platform',35,35);b.advance(37);b.request('c',37);b.depart('c',37)
    assert b.onboard('c')==2
    b.arrive('b','destination',50);b.arrive('c','destination',50);b.advance(53)
    assert b.summary()['completed_passengers']==3
    assert b.summary()['successful_connections']==1


def test_mileage_uses_the_actual_number_of_cars():
    from random_disruptions import Mileage
    m=Mileage(7,{'short':4,'long':10},None,60)
    m.travel('short',1609.344);m.travel('long',1609.344)
    assert m.total=={'short':4,'long':10}
    with pytest.raises(ValueError,match='car'):m.travel('unknown',10)


@pytest.mark.parametrize('rolling',[True,False])
def test_declared_acceleration_and_braking_control_actual_motion(rolling):
    from physical_core import Engine,Protection,Task,Motion
    from terminal_control import ServiceMotion
    e=Engine(Protection({'track':3000},{}),0,rolling_parts={'track'} if rolling else None,
        vehicle_kinematics={'train':dict(acceleration=0.5,braking=0.6)})
    if not rolling:e.service_motion=ServiceMotion(e)
    segments=[dict(part_id='track',from_m=500,to_m=1500,length_m=1000,speed_cap_m_s=20)]
    def program():yield Task('service:trip:0',[[dict(segments=segments)]],0)
    e.add('train',program(),'track',500);e.run(200)
    expected=Motion(segments,acceleration=.5,braking=.6).duration
    movement=e.moves[0]
    assert abs(movement['end_s']-movement['motion_start_s']-expected)<1.5
    assert not e.check_body_coverage(.5)['unprotected_body_samples']


def test_missing_vehicle_kinematics_is_rejected():
    from physical_core import Engine,Protection,Task
    e=Engine(Protection({'track':3000},{}),0,vehicle_kinematics={})
    def program():yield Task('empty',[[dict(segments=[dict(part_id='track',from_m=500,to_m=1500,length_m=1000,speed_cap_m_s=20)])]],0)
    with pytest.raises(ValueError,match='kinematics'):e.add('train',program(),'track',500)


def test_passenger_service_rates_are_per_vehicle():
    from test_journey_passengers import setup
    b=setup(boarding_rate={'a':1,'b':.5,'c':1},alighting_rate={'a':2,'b':1,'c':1})
    b.stop('a','origin',0,0);b.advance(2);b.request('a',2);b.depart('a',2)
    b.arrive('a','transfer',20);b.stop('b','platform',25,25);b.advance(31)
    assert b.summary()['successful_connections']==0
    b.advance(34);assert b.summary()['successful_connections']==0
    b.advance(35);assert b.summary()['successful_connections']==2


@pytest.mark.parametrize('field',['boarding_rate','alighting_rate'])
@pytest.mark.parametrize('value',[{}, {'a':1}, {'a':1,'b':0,'c':1}, {'a':1,'b':float('nan'),'c':1}])
def test_invalid_or_incomplete_vehicle_rates_rejected(field,value):
    from test_journey_passengers import setup
    with pytest.raises(ValueError,match='rate'):
        setup(**{field:value})


def test_vehicle_rates_are_copied_and_public_estimate_uses_inbound_train():
    from test_journey_passengers import setup
    rates={'a':2,'b':1,'c':1}
    b=setup(alighting_rate=rates)
    rates['a']=.01
    b.stop('a','origin',0,0);b.advance(2);b.request('a',2);b.depart('a',2)
    estimate=b.public_transfers('platform','G',{('a','transfer'):20})
    assert estimate['estimated_walk_remaining_s']==29  # 18 ride + 1 alight + 10 walk
    b.arrive('a','transfer',20);b.advance(21)
    assert b.portions['p'].state=='walking'


def test_waiting_rule_uses_each_vehicle_boarding_rate():
    from planned_controllers import PassengerWaitingRule
    from planned_environment import FEATURES
    from types import SimpleNamespace
    fields=dict(at_station=1,ready_in=0,waiting_here=10,walking_here=0,free_places_here=10,
        holding_remaining=120,next_departure_here=60,onboard=10)
    o=SimpleNamespace(active=True,action_mask=(True,True,True),vector=lambda:[fields.get(k,0) for k in FEATURES])
    rule=PassengerWaitingRule({'fast':1,'slow':.2})
    assert rule.act({'fast':o,'slow':o})=={'fast':0,'slow':2}


def test_restore_during_boarding_preserves_vehicle_rates_and_passengers():
    import pickle
    from test_journey_passengers import setup
    b=setup(boarding_rate={'a':1,'b':.5,'c':1},alighting_rate={'a':2,'b':.5,'c':1})
    b.stop('a','origin',0,0);b.advance(2);b.request('a',2);b.depart('a',2)
    b.arrive('a','transfer',20);b.stop('b','platform',25,25);b.advance(33)
    restored=pickle.loads(pickle.dumps(b))
    for bridge in (b,restored):
        bridge.advance(35);bridge.request('b',35);bridge.depart('b',35)
        bridge.arrive('b','destination',50);bridge.advance(53)
        assert bridge.summary()['completed_passengers']==0
        bridge.advance(54)
        assert bridge.summary()['completed_passengers']==2
    assert b.snapshot()==restored.snapshot()
