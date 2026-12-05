from test_journey_passengers import setup


def test_half_open_cars_slow_alighting_and_the_public_connection_estimate():
    b=setup(platform_rate_factors={('L','transfer'):.5})
    b.stop('a','origin',0,0);b.advance(2);b.request('a',2);b.depart('a',2)
    assert b.public_transfers('platform','G',{('a','transfer'):20})['estimated_walk_remaining_s']==32
    b.arrive('a','transfer',20);b.advance(22)
    assert b.portions['p'].state=='alighting'
    b.advance(24);assert b.portions['p'].state=='walking'
    assert b.capacity_for('a')==10


def test_half_open_cars_slow_boarding_without_reducing_train_capacity():
    b=setup(platform_rate_factors={('L','origin'):.5})
    b.stop('a','origin',0,0);b.advance(2)
    assert b.portions['p'].state=='boarding'
    b.advance(4);assert b.portions['p'].state=='onboard'
    assert b.capacity_for('a')==10


def test_waiting_rule_uses_the_current_platform_boarding_rate():
    from planned_controllers import PassengerWaitingRule
    from planned_environment import FEATURES
    from types import SimpleNamespace
    fields=dict(at_station=1,ready_in=0,waiting_here=10,free_places_here=10,
        holding_remaining=120,next_departure_here=60,onboard=10)
    o=SimpleNamespace(active=True,action_mask=(True,True,True),
        vector=lambda:[fields.get(k,0) for k in FEATURES],boarding_rate=1.)
    rule=PassengerWaitingRule(1.)
    assert rule.act({'train':o})=={'train':0}
    o.boarding_rate=.2
    assert rule.act({'train':o})=={'train':2}
