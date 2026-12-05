import sys
from pathlib import Path
import pytest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))


def trip(id,service,*calls):
    return dict(id=id,service=service,stops=[dict(platform=p,arrival_s=a,departure_s=d) for p,a,d in calls])


def inputs():
    trips=[trip('direct','L',('o',0,10),('d',100,100)),
        trip('incoming','L',('o',0,10),('x',30,30)),
        trip('too_soon','G',('y',35,35),('d',50,50)),
        trip('connection','G',('y',40,40),('d',70,70))]
    complexes={'o':'O','x':'X','y':'X','d':'D'}
    walks=[dict(from_platform='x',to_platform='y',walking_s=10)]
    demand=[dict(id='people',count=7,arrival_s=5,origin='O',destination='D')]
    return trips,complexes,walks,demand


def test_fastest_arrival_includes_walk_once_and_keeps_intended_connection():
    from passenger_routes import assign_routes
    trips,complexes,walks,demand=inputs()
    result=assign_routes(trips,complexes,walks,demand)
    g=result['journeys'][0]
    assert [leg['intended_trip'] for leg in g['legs']]==['incoming','connection']
    assert g['walking_s']==[10] and g['walking_estimate_s']==[10]
    assert g['count']==7 and g['arrival_s']==5
    assert result['choices'][0]['scheduled_arrival_s']==70
    assert result['ready'] and not result['unresolved']
    trips[3]['actual_delay_s']=1000;trips[3]['free_places']=0
    assert assign_routes(trips,complexes,walks,demand)==result
    assert assign_routes(list(reversed(trips)),complexes,list(reversed(walks)),demand)==result


def test_slower_transfer_loses_to_direct_and_ties_prefer_direct():
    from passenger_routes import assign_routes
    trips,complexes,walks,demand=inputs()
    for arrival in (100,120):
        trips[3]['stops'][-1].update(arrival_s=arrival,departure_s=arrival)
        result=assign_routes(trips,complexes,walks,demand)
        assert result['journeys'][0]['legs'][0]['intended_trip']=='direct'
        assert len(result['journeys'][0]['legs'])==1


def test_unreachable_people_are_retained_and_block_input_readiness():
    from passenger_routes import assign_routes
    trips,complexes,walks,demand=inputs();demand[0]['arrival_s']=11
    result=assign_routes(trips,complexes,walks,demand)
    assert not result['ready'] and not result['journeys']
    assert result['unresolved'][0]['demand']==demand[0]
    assert result['requested_passengers']==7 and result['unassigned_passengers']==7


def test_only_explicit_directed_platform_transfers_are_allowed():
    from passenger_routes import assign_routes
    trips,complexes,walks,demand=inputs();trips=trips[1:]
    assert not assign_routes(trips,complexes,[],demand)['ready']
    trips[0]['service']='F'
    assert assign_routes(trips,complexes,walks,demand)['ready']


def test_multiple_transfers_and_same_platform_connections():
    from passenger_routes import assign_routes
    trips=[trip('one','1',('o',0,10),('a',20,20)),
        trip('ell','L',('b',30,30),('c',40,40)),
        trip('gee','G',('c',45,45),('d',60,60))]
    complexes=dict(o='O',a='A',b='A',c='C',d='D')
    demand=[dict(id='p',count=3,arrival_s=0,origin='O',destination='D')]
    result=assign_routes(trips,complexes,[dict(from_platform='a',to_platform='b',walking_s=10)],demand)
    assert [l['service'] for l in result['journeys'][0]['legs']]==['1','L','G']
    assert result['journeys'][0]['walking_s']==[10,0]
    assert result['choices'][0]['scheduled_arrival_s']==60


def test_later_arrival_with_fewer_changes_can_win_the_final_tie():
    from passenger_routes import assign_routes
    trips=[trip('early','1',('o',0,1),('a',2,2)),trip('shuttle','L',('a',3,3),('x',4,4)),
        trip('direct_to_x','F',('o',0,2),('x',8,8)),trip('last','G',('x',10,10),('d',20,20))]
    result=assign_routes(trips,dict(o='O',a='A',x='X',d='D'),[],[dict(id='p',count=1,arrival_s=0,origin='O',destination='D')])
    assert [l['intended_trip'] for l in result['journeys'][0]['legs']]==['direct_to_x','last']


def test_zero_time_connections_and_cycles_terminate_deterministically():
    from passenger_routes import assign_routes
    trips=[trip('z-first','L',('o',0,10),('x',10,10)),trip('a-last','G',('x',10,10),('d',20,20)),
        trip('loop','F',('x',10,10),('o',10,10))]
    args=(dict(o='O',x='X',d='D'),[],[dict(id='p',count=1,arrival_s=0,origin='O',destination='D')])
    result=assign_routes(trips,*args)
    assert result['choices'][0]['scheduled_arrival_s']==20
    assert result==assign_routes(list(reversed(trips)),*args)


def test_routes_cannot_add_services_outside_the_approved_nineteen():
    from passenger_routes import assign_routes
    with pytest.raises(ValueError,match='19'):
        assign_routes([trip('b','B',('o',0,10),('d',20,20))],dict(o='O',d='D'),[],[])


def test_invalid_inputs_are_not_silently_used():
    from passenger_routes import assign_routes
    trips,complexes,walks,demand=inputs()
    with pytest.raises(ValueError):assign_routes(trips+[trips[0]],complexes,walks,demand)
    walks[0]['walking_s']=-1
    with pytest.raises(ValueError):assign_routes(trips,complexes,walks,demand)


def test_prepared_routes_feed_passenger_engine_and_remain_fixed():
    from passenger_routes import prepare_config
    from test_planned_journey_integration import TransferRailway
    from planned_environment import PlannedEnvironment
    from lg_planned import passenger_factory
    config=dict(capacity=10,boarding_rate=1,alighting_rate=1,
        platform_complexes={'L0':'O','L1':'X','L2':'Z','G0':'OTHER','G1':'X','G2':'D'},
        walking_links=[dict(from_platform='L1',to_platform='G1',walking_s=20)],
        demand=[dict(id='riders',count=2,arrival_s=0,origin='O',destination='D')])
    prepared=prepare_config(TransferRailway(),config,{'L':'L','G':'G'})
    builder=passenger_factory(prepared)
    prepared['journeys'][0]['legs'][1]['intended_trip']='changed-after-preparation'
    for delay in (False,True):
        env=PlannedEnvironment(TransferRailway,builder,reward_mode='transfer');env.reset()
        original=dict(env.motion.passengers.groups)
        while not env.done:
            actions={v:2 if o.active else 0 for v,o in env.observe().items()}
            if delay and env.sim.engine.now<100:actions['L']=0
            env.step(actions)
        assert env.motion.passengers.groups==original
        assert original['riders'].legs[1].intended_trip=='G'
        assert env.motion.passengers.summary()['requested_passengers']==2


def test_unresolved_routes_cannot_start_passenger_simulation():
    from lg_planned import passenger_factory
    with pytest.raises(ValueError,match='Unresolved'):
        passenger_factory(dict(journeys=[],route_assignment=dict(ready=False)))
