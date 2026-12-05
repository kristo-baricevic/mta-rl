import sys
from pathlib import Path
from shapely.geometry import LineString
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from expanded_connectors import ContactGraph
from expanded_protection import make_protection


def test_distinct_mainline_tracks_at_shared_drawn_contact_do_not_lock_each_other():
    from expanded_protection import contact_groups
    from physical_core import Protection,Route
    # The source draws the two separately identified tracks together locally.
    # Their complete geometries are distinct; the named crossover joins them.
    graph=ContactGraph({'a':LineString([(0,0),(400,0),(600,0),(1000,0)]),
                        'b':LineString([(0,10),(400,0),(600,0),(1000,10)]),
                        'switch':LineString([(500,0),(550,10)])},unit_m=1.)
    groups=contact_groups(graph,switch_parts={'switch'})
    p=Protection({k:max(v) for k,v in graph.cuts.items()},groups,length=100)
    p.park('one','a',500)
    assert p.can_acquire('two',p.parked('b',500,'two'))
    crossing=p.interval_resources('switch',0,10)
    assert not p.can_acquire('two',crossing)
    p.remove('one');p.park('one','b',500)
    assert not p.can_acquire('two',crossing)
    p.remove('one');p.acquire('crossing',crossing)
    assert not p.can_acquire('one',p.parked('a',500,'one'))
    assert not p.can_acquire('two',p.parked('b',500,'two'))


def test_actual_crossing_angles_stay_exclusive_even_with_named_connector():
    from expanded_protection import contact_groups
    from physical_core import Protection
    graph=ContactGraph({'a':LineString([(0,500),(1000,500)]),
                        'b':LineString([(500,0),(500,1000)]),
                        'switch':LineString([(500,500),(550,550)])},unit_m=1.)
    p=Protection({k:max(v) for k,v in graph.cuts.items()},contact_groups(graph,{'switch'}),length=100)
    p.park('one','a',500)
    assert not p.can_acquire('two',p.parked('b',500,'two'))


def test_duplicate_geometry_does_not_create_two_tracks():
    graph=ContactGraph({'a':LineString([(0,0),(1000,0)]),'alias':LineString([(1000,0),(0,0)])},unit_m=1.)
    p=make_protection(graph,[],{'one':100,'two':100})
    p.park('one','a',500)
    assert not p.can_acquire('two',p.parked('alias',500,'two'))


def test_parallel_tracks_remain_separate_at_a_crossover():
    graph=ContactGraph({'a':LineString([(0,0),(1000,0)]),'b':LineString([(0,10),(1000,10)]),
                        'switch':LineString([(400,0),(500,10)])},unit_m=1.)
    p=make_protection(graph,[],{'one':100,'two':100})
    p.park('one','a',400)
    assert p.can_acquire('two',p.parked('b',400,'two'))
    assert not p.can_acquire('two',p.interval_resources('switch',0,50))
