import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from test_passenger_routes import trip


def test_deadline_respects_walking_and_exact_boarding_time():
    from route_reachability import Reachability
    trips=[trip('first','L',('a',10,10),('b',20,20)),trip('second','G',('c',30,30),('d',40,40))]
    links=[dict(from_platform='b',to_platform='c',walking_s=10)]
    r=Reachability(trips,{p:p for p in 'abcd'},links)
    assert r.latest_boarding('d')['a']==10
    links[0]['walking_s']=11
    assert Reachability(trips,{p:p for p in 'abcd'},links).latest_boarding('d')['a']==float('-inf')


def test_zero_time_connections_do_not_depend_on_trip_id_order():
    from route_reachability import Reachability
    trips=[trip('z','L',('a',10,10),('b',10,10)),trip('a','G',('b',10,10),('c',10,10))]
    assert Reachability(trips,{p:p for p in 'abc'},[]).latest_boarding('c')['a']==10


def test_no_initial_or_final_walk_is_invented():
    from route_reachability import Reachability
    trips=[trip('train','L',('b',10,10),('c',20,20))]
    links=[dict(from_platform='a',to_platform='b',walking_s=1),dict(from_platform='c',to_platform='d',walking_s=1)]
    r=Reachability(trips,{p:p for p in 'abcd'},links)
    assert r.latest_boarding('c')['a']==float('-inf')
    assert r.latest_boarding('d')['b']==float('-inf')


def test_independent_reachability_agrees_with_route_choice_on_random_networks():
    import random
    from route_reachability import Reachability
    from passenger_routes import ScheduledRouter
    for seed in range(20):
        rng=random.Random(seed);trips=[]
        for i in range(15):
            a,b,c=rng.sample(list('abcdef'),3);start=rng.randrange(20)
            middle=start+rng.randrange(5);end=middle+rng.randrange(5)
            trips.append(trip(str(i),'L',(a,start,start),(b,middle,middle),(c,end,end)))
        complexes={p:p for p in 'abcdef'};links=[dict(from_platform='b',to_platform='c',walking_s=2)]
        independent=Reachability(trips,complexes,links).latest_boarding('f')
        production=ScheduledRouter(trips,complexes,links).destination_profile('f')
        for origin in 'abcde':
            for at in (0,5,10,15,20,25):assert (at<=independent[origin])==(production.search(origin,at) is not None)
