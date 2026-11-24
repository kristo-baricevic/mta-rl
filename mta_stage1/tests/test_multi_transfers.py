import sys
from pathlib import Path
import pytest
sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'experiments'))
from multi_transfer_scenario import run,SeveralTrains,passengers,TRAVEL,PLAN
from rail_environment import RailEnvironment
from controller_interface import DepartWhenAllowed

def test_multiple_full_trains_leave_queue_until_space_arrives():
    e=run();p=e.passengers.engine;s=p.summary()
    assert s['accounted_passengers']==s['completed_passengers']==12
    assert s['missed_connections']==12 and s['successful_connections']==0
    boarded={trip:sum(x.count for x in p.portions.values() if x.boarded_trip==trip) for trip in ['c1','c2','c3','c4']}
    assert boarded=={'c1':0,'c2':0,'c3':3,'c4':9}
    assert next(x for x in p.portions.values() if x.boarded_trip=='c3').root_id=='a'
    assert not e.sim.engine.audit()['occupancy_errors']
    assert not e.sim.engine.check_body_coverage(.25)['unprotected_body_samples']
    elapsed=sum(x.count*(x.completed_s-p.groups[x.root_id].start_s) for x in p.portions.values())
    assert sum(s['person_seconds'].values())==pytest.approx(elapsed)

def test_repeated_left_behind_events_are_reported_without_double_counting_people():
    e=run();events=[r for r in e.passengers.engine.timeline if r['event']=='left_behind']
    assert sum(r['count'] for r in events if r['trip_id']=='c2')==9
    assert sum(r['count'] for r in events if r['trip_id']=='c3')==6
    assert e.passengers.engine.summary()['missed_connections']==12

def test_reversing_input_order_preserves_queue_and_physical_results():
    a,b=run(),run(reverse=True)
    assert a.passengers.engine.summary()==b.passengers.engine.summary()
    assert a.passengers.engine.timeline==b.passengers.engine.timeline
    assert a.sim.engine.moves==b.sim.engine.moves

def test_cutoff_retains_waiting_and_still_walking_groups():
    e=run(cutoff=640);s=e.passengers.engine.summary()
    assert s['accounted_passengers']==12
    assert s['states']['waiting']==6 and s['states']['walking']==3 and s['states']['onboard']==3
    assert s['unfinished_passengers']==12

def test_minimum_stop_wakes_train_at_the_right_time_without_other_events():
    e=run(minimum_stop=150)
    movement=next(m for m in e.sim.engine.moves if m['label']=='service:c4:1')
    assert movement['motion_start_s']==950

def test_late_connecting_train_uses_actual_arrival_not_schedule():
    plan=dict(PLAN,c3=(660,640))
    e=RailEnvironment(simulator_factory=lambda:SeveralTrains(plan),passenger_factory=passengers)
    e.reset();e.run(DepartWhenAllowed())
    p=e.passengers.engine
    started=next(r for r in p.timeline if r['event']=='boarding_started' and r['trip_id']=='c3')
    assert started['time_s']==660
    assert p.trains['c3'].departed_s==670
    assert p.summary()['completed_passengers']==12

def test_boarding_delay_reaches_next_stop_and_later_group_waits():
    from passengers import PassengerGroup,TrainVisit
    from live_passengers import IncomingTransfer,LiveTransfers
    def bridge():
        return LiveTransfers([
            IncomingTransfer('in_a','transfer',PassengerGroup('a',8,0,538,'transfer','B','c3','destination')),
            IncomingTransfer('in_b','transfer',PassengerGroup('b',4,0,389,'transfer','B','c3','destination'))],
            [TrainVisit('c3','B','transfer',0,640,20),TrainVisit('c4','B','transfer',0,840,20)])
    e=RailEnvironment(simulator_factory=SeveralTrains,passenger_factory=bridge)
    e.reset();e.run(DepartWhenAllowed())
    moves={m['label']:m for m in e.sim.engine.moves}
    assert moves['service:c3:1']['motion_start_s']==646
    assert moves['service:c3:1']['end_s']==pytest.approx(646+TRAVEL)
    assert next(p for p in e.passengers.engine.portions.values() if p.root_id=='b').boarded_trip=='c4'
    assert e.passengers.engine.summary()['completed_passengers']==12

@pytest.mark.parametrize('seed',range(12))
def test_varied_lateness_capacity_and_counts_conserve_people_and_time(seed):
    import random
    from dataclasses import replace
    randomizer=random.Random(seed)
    plan={trip:(arrival+randomizer.randrange(0,90),departure) for trip,(arrival,departure) in PLAN.items()}
    original=passengers()
    incoming=[replace(i,group=replace(i.group,count=randomizer.randrange(1,15),walk_s=randomizer.randrange(0,180))) for i in original.incoming]
    visits=[replace(v,capacity=capacity,initial_occupancy=randomizer.randrange(capacity+1),boarding_rate=.5+randomizer.random()*2)
            for v in original.visits for capacity in [randomizer.randrange(1,20)]]
    from live_passengers import LiveTransfers
    e=RailEnvironment(simulator_factory=lambda:SeveralTrains(plan),passenger_factory=lambda:LiveTransfers(incoming,visits))
    e.reset();e.run(DepartWhenAllowed());p=e.passengers.engine;s=p.summary()
    assert s['accounted_passengers']==sum(i.group.count for i in incoming)
    assert s['successful_connections']+s['missed_connections']+s['unresolved_connections']==s['accounted_passengers']
    assert sum(s['person_seconds'].values())==pytest.approx(sum(x.count*((x.completed_s if x.completed_s is not None else 1000)-p.groups[x.root_id].start_s) for x in p.portions.values()))
    for x in p.portions.values():
        if x.boarded_trip:
            assert x.board_started_s>=x.walk_completed_s
            if x.departed_s is not None:assert x.departed_s>=x.board_completed_s
    assert not e.sim.engine.audit()['occupancy_errors']
