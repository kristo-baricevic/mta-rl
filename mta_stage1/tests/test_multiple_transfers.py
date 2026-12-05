"""More than one transfer keeps every rider, every wait, and intended trip."""
import sys,pickle
from pathlib import Path
from types import SimpleNamespace
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))


def setup():
    from journey_passengers import Journey,Leg,JourneyPassengers
    from physical_core import Engine,Protection
    spec={'a':('1','origin','first',0),'b':('L','second','third',30),
          'c':('G','fourth','destination',59),'d':('G','fourth','destination',80)}
    duties={k:[dict(instance_id=k,source_trip_id=k,service_epoch_utc_s=0)] for k in spec}
    times={k:[dict(stop_id=s,arrival_s=t+i*20,departure_s=t+i*20) for i,s in enumerate((a,b))]
        for k,(_,a,b,t) in spec.items()}
    sim=SimpleNamespace(engine=Engine(Protection({'track':1000},{}),0),duties=duties,times=times)
    g=Journey('p',2,0,(Leg('1','origin','first','a'),Leg('L','second','third','b'),
        Leg('G','fourth','destination','c')),(10,7),(10,7))
    bridge=JourneyPassengers([g],{k:v[0] for k,v in spec.items()},capacity={'a':2,'b':2,'c':1,'d':2},boarding_rate=1,alighting_rate=1)
    bridge.bind(sim);return bridge


def reach_second_train(b):
    b.stop('a','origin',0,0);b.advance(2);b.request('a',2);b.depart('a',2)
    b.arrive('a','first',20);b.stop('b','second',30,30);b.advance(34)
    b.request('b',34);b.depart('b',34)


def test_later_connection_is_visible_before_the_previous_train_arrives():
    b=setup();reach_second_train(b)
    p=b.public_transfers('fourth','G',{('b','third'):50})
    assert p['inbound']==2 and p['estimated_walk_remaining_s']==25
    assert b.transfer_links['third']=={('G','fourth')}


def test_second_transfer_full_train_and_resume_preserve_counts_and_time():
    b=setup();reach_second_train(b)
    b.arrive('b','third',50);b.stop('c','fourth',58,58);b.advance(59)
    restored=pickle.loads(pickle.dumps(b))
    for bridge in (b,restored):
        bridge.advance(60);bridge.request('c',60);bridge.depart('c',60)
        bridge.arrive('c','destination',70);bridge.advance(71)
        bridge.stop('d','fourth',80,80);bridge.advance(81);bridge.request('d',81);bridge.depart('d',81)
        bridge.arrive('d','destination',90);bridge.advance(91)
        assert bridge.summary()==dict(requested_passengers=2,completed_passengers=2,unfinished_passengers=0,
            successful_connections=3,person_seconds=162)
        assert bridge.groups['p'].legs[-1].intended_trip=='c'
    assert b.snapshot()==restored.snapshot()
