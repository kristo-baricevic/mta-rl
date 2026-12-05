import sys
from pathlib import Path
from types import SimpleNamespace
import pytest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))


def setup(count=2,capacity=10,walk=10,boarding_rate=1,alighting_rate=1,platform_rate_factors=None):
    from journey_passengers import Journey,Leg,JourneyPassengers
    from physical_core import Engine,Protection
    trips={'a':('L',('origin','transfer')), 'b':('G',('platform','destination')),
           'c':('G',('platform','destination'))}
    duties={k:[dict(instance_id=k,source_trip_id=k,service_epoch_utc_s=0)] for k in trips}
    times={k:[dict(stop_id=s,arrival_s=i*100,departure_s=i*100) for i,s in enumerate(stops)] for k,(_,stops) in trips.items()}
    sim=SimpleNamespace(engine=Engine(Protection({'track':1000},{}),0),duties=duties,times=times)
    group=Journey('p',count,0,(Leg('L','origin','transfer','a'),Leg('G','platform','destination','b')),(walk,),(10,))
    bridge=JourneyPassengers([group],{k:v[0] for k,v in trips.items()},capacity=capacity,boarding_rate=boarding_rate,alighting_rate=alighting_rate,platform_rate_factors=platform_rate_factors)
    bridge.bind(sim)
    return bridge


def test_full_journey_time_and_single_success_after_walking():
    b=setup();b.stop('a','origin',0,0);b.advance(0);b.advance(2)
    b.request('a',2);b.depart('a',2)
    b.arrive('a','transfer',20);b.advance(22)
    assert b.summary()['person_seconds']==44
    b.stop('b','platform',25,25);b.advance(32)
    assert b.summary()['successful_connections']==0
    b.advance(34)
    assert b.summary()['successful_connections']==2
    b.request('b',34);b.depart('b',34);b.arrive('b','destination',50);b.advance(52)
    assert b.summary()['completed_passengers']==2
    assert b.summary()['person_seconds']==104 # Two people from t=0 to t=52.
    b.advance(100);assert b.summary()['person_seconds']==104


def test_full_train_keeps_every_passenger_for_later_service():
    b=setup(count=3,capacity=2);b.stop('a','origin',0,0);b.advance(2)
    b.request('a',2);b.depart('a',2);b.arrive('a','transfer',20);b.advance(32)
    # One person never boards the incoming train, but stays in the accounting.
    assert b.summary()['unfinished_passengers']==3
    b.stop('b','platform',32,32);b.advance(34);b.request('b',34);b.depart('b',34)
    b.arrive('b','destination',50);b.advance(52)
    assert b.summary()['completed_passengers']==2
    assert b.summary()['unfinished_passengers']==1
    assert b.summary()['person_seconds']==156 # 2*52 completed + 1*52 still waiting.


def test_missed_connection_boards_later_train_without_success_bonus():
    b=setup();b.stop('a','origin',0,0);b.advance(2);b.request('a',2);b.depart('a',2)
    b.stop('b','platform',10,10);b.advance(10);b.request('b',10);b.depart('b',10)
    b.arrive('a','transfer',20);b.advance(32)
    b.stop('c','platform',35,35);b.advance(37);b.request('c',37);b.depart('c',37)
    b.arrive('c','destination',50);b.advance(52)
    assert b.summary()['completed_passengers']==2 and b.summary()['successful_connections']==0


def test_hidden_walking_draw_does_not_change_public_estimate():
    bridges=[setup(walk=w) for w in (15,30)]
    for b in bridges:
        b.stop('a','origin',0,0);b.advance(2);b.request('a',2);b.depart('a',2)
        b.arrive('a','transfer',20);b.advance(25)
    assert bridges[0].public_transfers('platform','G')==bridges[1].public_transfers('platform','G')


def test_decision_at_walk_completion_precedes_new_boarding():
    b=setup();b.stop('a','origin',0,0);b.advance(2);b.request('a',2);b.depart('a',2)
    b.arrive('a','transfer',20);b.stop('b','platform',25,25);b.advance(32,before_decision=True)
    assert b.public_transfers('platform','G')['waiting']==2
    b.request('b',32);b.advance(32)
    assert b.onboard('b')==0
    b.depart('b',32)
    assert b.summary()['unfinished_passengers']==2


def test_transfer_observation_includes_people_still_on_incoming_train():
    b=setup(walk=30);b.stop('a','origin',0,0);b.advance(2);b.request('a',2);b.depart('a',2)
    observed=b.public_transfers('platform','G',{('a','transfer'):20})
    assert observed['inbound']==2 and observed['in_transit']==2
    assert observed['waiting']==observed['walking']==0
    assert observed['estimated_walk_remaining_s']==30 # (20-2) travel + 2 alighting + base walk 10, not sampled 30.
