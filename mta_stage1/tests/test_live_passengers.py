"""Small physical trains: transfer times come from their actual movements."""
import sys
from pathlib import Path
import pytest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from physical_core import Engine,Protection,Task
from rail_environment import RailEnvironment
from controller_interface import DepartWhenAllowed
from passengers import PassengerGroup,TrainVisit
from live_passengers import LiveTransfers,IncomingTransfer

TRAVEL=1000/20 + 20/(2*1.1) + 20/(2*1.)

class TransferRailway:
    def __init__(self):
        self.engine=Engine(Protection({'a':3000,'b':3000},{},length=150,margin=25,cell=25),0)
        self.cutoff=600
    def initialize(self):
        def program(trip,track,departure):
            for i,(a,b) in enumerate([(500,1500),(1500,2500)]):
                leave=departure if i==0 else max(self.engine.now+10,300)
                if getattr(self,'passenger_bridge',None):self.passenger_bridge.stop(trip,['origin','transfer'][i],self.engine.now,leave)
                result=yield Task(f'service:{trip}:{i}',[[dict(segments=[dict(part_id=track,from_m=a,to_m=b,length_m=1000,speed_cap_m_s=20)])]],leave)
                if getattr(self,'passenger_bridge',None):self.passenger_bridge.arrive(trip,['transfer','destination'][i],self.engine.now)
        self.engine.add('inbound',program('inbound','a',0),'a',500)
        self.engine.add('outbound',program('outbound','b',100),'b',500)

def bridge(walk=120,count=1,capacity=10):
    return LiveTransfers([IncomingTransfer('inbound','transfer',PassengerGroup('people',count,0,walk,'transfer','B','outbound','destination'))],
                         [TrainVisit('outbound','B','transfer',0,300,capacity)])

def run(walk=120,count=1,capacity=10):
    e=RailEnvironment(simulator_factory=TransferRailway,passenger_factory=lambda:bridge(walk,count,capacity))
    e.reset();e.run(DepartWhenAllowed());return e

def test_real_arrival_starts_walk_and_real_destination_completes_journey():
    e=run();p=e.passengers.engine.portions['people/0000']
    assert p.walk_completed_s==pytest.approx(TRAVEL+120)
    assert p.board_started_s==pytest.approx(TRAVEL+120) and p.board_completed_s==pytest.approx(TRAVEL+121)
    assert p.departed_s==300 and p.completed_s==pytest.approx(300+TRAVEL+1)
    assert e.passengers.engine.summary()['completed_passengers']==1
    assert not e.sim.engine.audit()['occupancy_errors']

def test_boarding_in_progress_holds_the_physical_train():
    e=run(walk=298-TRAVEL,count=5)
    move=next(m for m in e.sim.engine.moves if m['label']=='service:outbound:1')
    assert move['motion_start_s']==303
    assert e.passengers.engine.summary()['successful_connections']==5

def test_exact_departure_arrival_misses_and_stays_counted():
    e=run(walk=300-TRAVEL)
    assert e.passengers.engine.summary()['missed_connections']==1
    assert e.passengers.engine.summary()['states']['waiting']==1

def test_capacity_leaves_three_people_waiting():
    e=run(count=5,capacity=2)
    s=e.passengers.engine.summary()
    assert s['completed_passengers']==2 and s['states']['waiting']==3
    assert s['accounted_passengers']==5

def test_reset_repeats_passenger_and_train_results():
    e=run();first=e.passengers.engine.summary();moves=list(e.sim.engine.moves)
    e.reset();e.run(DepartWhenAllowed())
    assert e.passengers.engine.summary()==first and e.sim.engine.moves==moves

def test_inbound_train_waits_until_people_have_gotten_off():
    def passengers():
        b=bridge()
        from dataclasses import replace
        b.incoming=tuple(replace(i,alighting_s=400) for i in b.incoming)
        return b
    e=RailEnvironment(simulator_factory=TransferRailway,passenger_factory=passengers)
    e.reset();e.run(DepartWhenAllowed())
    move=next(m for m in e.sim.engine.moves if m['label']=='service:inbound:1')
    assert move['motion_start_s']==pytest.approx(TRAVEL+400)

def test_disabled_passengers_leave_physical_run_unchanged():
    reference=TransferRailway();reference.initialize();reference.engine.run(reference.cutoff)
    e=RailEnvironment(simulator_factory=TransferRailway)
    e.reset();e.run(DepartWhenAllowed())
    assert e.sim.engine.moves==reference.engine.moves
    assert e.sim.engine.p.intervals==reference.engine.p.intervals
