import sys,math
from pathlib import Path
import pytest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from passengers import PassengerEngine,PassengerGroup,TrainVisit

def train(trip='intended',open_s=299,departure_s=300,capacity=10,**kwargs):
    return TrainVisit(trip,'B','transfer',open_s,departure_s,capacity,**kwargs)

def group(count=1,walk_s=120,group_id='people',start_s=0):
    return PassengerGroup(group_id,count,start_s,walk_s,'transfer','B','intended','destination')

def test_two_minute_walk_then_three_minutes_until_departure():
    e=PassengerEngine();e.add_train(train());e.add_group(group());e.run(300)
    p=next(iter(e.portions.values()))
    assert p.walk_completed_s==120 and p.board_started_s==299 and p.board_completed_s==300
    assert p.departed_s==300 and p.departed_s-p.walk_completed_s==180
    assert e.summary()['successful_connections']==1
    assert e.summary()['person_seconds']==dict(walking=120.,waiting=179.,boarding=1.,onboard=0.,alighting=0.)

def test_missed_connection_waits_for_next_eligible_train():
    e=PassengerEngine();e.add_train(train(open_s=50,departure_s=60))
    e.add_train(train('next',open_s=240,departure_s=300));e.add_group(group());e.run(300)
    p=next(iter(e.portions.values()))
    assert p.boarded_trip=='next' and p.connection_outcome=='miss'
    assert e.summary()['successful_connections']==0 and e.summary()['missed_connections']==1

def test_five_people_two_spaces_split_without_losing_anyone():
    e=PassengerEngine();e.add_train(train(open_s=240,capacity=2));e.add_group(group(5));e.run(300)
    s=e.summary();assert s['states']['onboard']==2 and s['states']['waiting']==3
    assert s['requested_passengers']==s['accounted_passengers']==5
    assert s['successful_connections']==2 and s['missed_connections']==3
    assert {p.root_id for p in e.portions.values()}=={'people'}
    assert sum(s['person_seconds'].values())==5*300

def test_full_train_leaves_everyone_waiting_then_next_train_boards_them():
    e=PassengerEngine();e.add_train(train(open_s=240,capacity=2,initial_occupancy=2))
    e.add_train(train('next',open_s=540,departure_s=600,capacity=5));e.add_group(group(5));e.run(300)
    assert e.summary()['states']['waiting']==5 and e.summary()['states']['onboard']==0
    e.run(600);assert e.summary()['states']['onboard']==5 and e.summary()['missed_connections']==5

def test_alighting_frees_capacity_before_boarding():
    e=PassengerEngine();e.add_train(train(open_s=240,capacity=2,initial_occupancy=2,alighting_count=1,alighting_rate=1))
    e.add_group(group(2));e.run(300)
    boarded=next(p for p in e.portions.values() if p.boarded_trip)
    assert boarded.board_started_s==241 and boarded.board_completed_s==242
    assert e.summary()['states']['waiting']==1

def test_exact_door_time_arrival_cannot_start_positive_duration_boarding():
    e=PassengerEngine();e.add_train(train(open_s=240));e.add_group(group(walk_s=300));e.run(300)
    assert e.summary()['states']['waiting']==1 and e.summary()['successful_connections']==0
    assert e.trains['intended'].departed_s==300

def test_departure_waits_for_committed_boarding_but_not_new_arrivals():
    e=PassengerEngine();e.add_train(train(open_s=298,boarding_rate=1))
    e.add_group(group(5,walk_s=298,group_id='first'))
    for n in range(12):e.add_group(group(1,walk_s=300+n*.1,group_id=f'later{n:02d}'))
    e.run(305)
    assert e.trains['intended'].departed_s==303
    assert e.summary()['successful_connections']==5 and e.summary()['states']['waiting']==12
    assert e.summary()['accounted_passengers']==17

def test_canceled_intended_train_does_not_delete_passengers():
    e=PassengerEngine();e.add_train(train(canceled=True));e.add_train(train('next',open_s=540,departure_s=600))
    e.add_group(group());e.run(600)
    p=next(iter(e.portions.values()));assert p.boarded_trip=='next' and p.connection_outcome=='miss'
    assert e.summary()['accounted_passengers']==1

def test_train_skipping_destination_cannot_take_waiting_passengers():
    e=PassengerEngine();e.add_train(train(stops=('other',)));e.add_train(train('next',open_s=540,departure_s=600))
    e.add_group(group());e.run(600)
    assert next(iter(e.portions.values())).boarded_trip=='next'

def test_waiting_time_and_cutoff_include_unserved_passengers():
    e=PassengerEngine();e.add_train(train(open_s=1000,departure_s=1100));e.add_group(group(10,walk_s=0));e.run(360)
    s=e.summary();assert s['person_seconds']['waiting']/60==60
    assert s['unfinished_passengers']==10 and s['accounted_passengers']==10

def test_split_groups_keep_all_elapsed_time_through_destination():
    e=PassengerEngine();e.add_train(train(open_s=240,capacity=2,arrivals=(('destination',600),)))
    e.add_train(train('next',open_s=540,departure_s=600,capacity=3,arrivals=(('destination',900),)))
    e.add_group(group(5));e.run(1000)
    s=e.summary();assert s['completed_passengers']==5 and s['successful_connections']==2
    expected=sum(p.count*p.completed_s for p in e.portions.values())
    assert sum(s['person_seconds'].values())==pytest.approx(expected)

def test_reversing_input_order_does_not_change_boarding_order():
    traces=[]
    for reverse in [False,True]:
        e=PassengerEngine();e.add_train(train(open_s=240,capacity=2))
        groups=[group(2,group_id='a'),group(2,group_id='b')]
        for p in reversed(groups) if reverse else groups:e.add_group(p)
        e.run(300);traces.append(e.timeline)
        assert next(p for p in e.portions.values() if p.boarded_trip).root_id=='a'
    assert traces[0]==traces[1]

@pytest.mark.parametrize('count',[0,-1,1.5,True])
def test_invalid_passenger_counts_rejected(count):
    with pytest.raises(ValueError):PassengerEngine().add_group(group(count))

@pytest.mark.parametrize('walk',[-1,float('nan'),float('inf')])
def test_invalid_walks_rejected(walk):
    with pytest.raises(ValueError):PassengerEngine().add_group(group(walk_s=walk))

def test_incremental_run_preserves_timeline_and_passenger_time():
    engines=[]
    for cutoffs in [(1000,), (120,241,300,600,1000)]:
        e=PassengerEngine()
        e.add_train(train(open_s=240,capacity=2,arrivals=(('destination',600),)))
        e.add_train(train('next',open_s=540,departure_s=600,arrivals=(('destination',900),)))
        e.add_group(group(5))
        for cutoff in cutoffs:e.run(cutoff)
        engines.append(e)
    assert engines[0].timeline==engines[1].timeline
    assert engines[0].summary()==engines[1].summary()

def test_last_service_miss_remains_in_results():
    e=PassengerEngine();e.add_train(train());e.add_group(group(walk_s=301));e.run(1000)
    assert e.summary()['missed_connections']==1
    assert e.summary()['unfinished_passengers']==1
    assert e.summary()['states']['waiting']==1

def test_minimum_stop_can_delay_departure_without_reopening_boarding():
    e=PassengerEngine();e.add_train(train(open_s=290,minimum_stop_s=20))
    e.add_group(group(walk_s=301));e.run(310)
    assert e.trains['intended'].departed_s==310
    assert e.summary()['states']['waiting']==1

def test_passengers_keep_their_intended_trip_when_an_earlier_train_arrives():
    e=PassengerEngine();e.add_train(train(open_s=240))
    e.add_train(train('earlier',open_s=150,departure_s=200));e.add_group(group());e.run(300)
    assert next(iter(e.portions.values())).boarded_trip=='intended'

def test_other_services_and_platforms_cannot_take_passengers():
    e=PassengerEngine();e.add_train(train(open_s=50,departure_s=60))
    e.add_train(TrainVisit('wrong_service','C','transfer',240,300,10))
    e.add_train(TrainVisit('wrong_platform','B','elsewhere',240,300,10))
    e.add_group(group());e.run(300)
    assert e.summary()['states']['waiting']==1
