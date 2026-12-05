import sys,random
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from test_passenger_routes import inputs,trip


def test_destination_profile_preserves_forward_route_choices_at_every_departure():
    from passenger_routes import ScheduledRouter
    trips,complexes,walks,_=inputs();router=ScheduledRouter(trips,complexes,walks)
    profile=router.destination_profile('D')
    for time in (0,5,10,10.001,20,40,100):
        assert profile.search('O',time)==router.search('O',time,{'D'}).get('D')


def test_profiles_match_forward_scan_with_cycles_walks_and_ties():
    from passenger_routes import ScheduledRouter
    for seed in range(20):
        rng=random.Random(seed);platforms=list('abcdef');trips=[]
        for i in range(20):
            a,b,c=rng.sample(platforms,3);start=rng.randrange(0,20)
            middle=start+rng.randrange(0,8);end=middle+rng.randrange(0,8)
            trips.append(trip(str(i),rng.choice(['L','G','1']),
                (a,start,start),(b,middle,middle),(c,end,end)))
        walks=[dict(from_platform='b',to_platform='c',walking_s=2),dict(from_platform='c',to_platform='b',walking_s=0)]
        router=ScheduledRouter(trips,{p:p for p in platforms},walks);profile=router.destination_profile('f')
        for origin in platforms[:-1]:
            for ready in (0,5,10,15,20,25):
                assert profile.search(origin,ready)==router.search(origin,ready,{'f'}).get('f'),(seed,origin,ready)
