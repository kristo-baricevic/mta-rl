import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from shapely.geometry import LineString


def test_connector_can_follow_multiple_geometry_parts_without_teleporting():
    from expanded_connectors import ContactGraph
    graph=ContactGraph({'a':LineString([(0,0),(10,0)]),'b':LineString([(10,0),(20,0)]),
        'c':LineString([(20,0),(30,0)])},unit_m=1)
    path=graph.route('a',5,'c',25-20)
    assert path['length_m']==20
    assert [s['part_id'] for s in path['segments']]==['a','b','c']
    assert not path['approved_for_simulation']


def test_crossing_and_disconnected_geometry_remain_disconnected():
    from expanded_connectors import ContactGraph
    graph=ContactGraph({'a':LineString([(0,0),(10,0)]),'b':LineString([(5,-5),(5,5)]),
        'c':LineString([(11,0),(20,0)])},unit_m=1)
    assert graph.route('a',5,'b',5) is None
    assert graph.route('a',5,'c',5) is None


def test_part_endpoint_may_meet_interior_but_not_a_different_level():
    from expanded_connectors import ContactGraph
    branch=LineString([(5,-1,0),(9,0,0),(15,0,0)])
    graph=ContactGraph({'a':LineString([(0,0,0),(10,0,0)]),'b':branch,
        'c':LineString([(10,0,5),(20,0,5)])},unit_m=1)
    assert abs(graph.route('a',5,'b',branch.length)['length_m']-10)<1e-6
    assert graph.route('a',5,'c',5) is None


def test_mainline_route_cannot_reverse_at_a_switch_to_make_a_path_work():
    from expanded_connectors import ContactGraph
    graph=ContactGraph({'a':LineString([(0,0),(10,0)]),
        'b':LineString([(10,0),(0,1)])},unit_m=1)
    assert graph.route('a',5,'b',5) is None


def test_connector_search_cannot_hide_a_detour_beyond_the_time_budget():
    from expanded_connectors import ContactGraph
    import pytest
    graph=ContactGraph({'a':LineString([(0,0),(10,0)]),'b':LineString([(10,0),(20,0)])},unit_m=1)
    assert graph.route('a',5,'b',5,max_distance_m=9) is None
    assert graph.route('a',5,'b',5,max_distance_m=10)['length_m']==10
    with pytest.raises(ValueError,match='distance'):
        graph.route('a',5,'b',5,max_distance_m=-1)


def test_two_endpoint_contacts_are_not_discarded_as_a_disconnection():
    from expanded_connectors import ContactGraph
    # The parts meet at b's start and a's end, with separate curves between.
    graph=ContactGraph({'a':LineString([(0,0),(10,0),(20,-1),(30,0)]),
        'b':LineString([(10,0),(20,1),(30,0),(40,0)])},unit_m=1)
    path=graph.route('a',5,'b',30,max_distance_m=40)
    assert path is not None and path['length_m']==35
    assert not path['approved_for_simulation']
def test_prescribed_path_does_not_reverse_at_a_passenger_waypoint():
    from expanded_connectors import ContactGraph
    from shapely.geometry import LineString
    graph=ContactGraph({'a':LineString([(0,0),(100,0)])},unit_m=1)
    assert graph.route('a',80,'a',20,initial_heading=(1,0),max_distance_m=100) is None
    route=graph.route('a',80,'a',20,initial_heading=(-1,0),final_heading=(-1,0),max_distance_m=100)
    assert route['length_m']==60
    assert graph.route('a',80,'a',20,initial_heading=(-1,0),final_heading=(1,0),max_distance_m=100) is None


def test_shortcut_must_not_use_an_opposing_operating_track():
    from expanded_connectors import ContactGraph
    graph=ContactGraph({'start':LineString([(0,0),(10,0)]),
        'wrong':LineString([(20,0),(10,0)]),
        'allowed':LineString([(10,0),(15,2),(20,0)]),
        'end':LineString([(20,0),(30,0)])},unit_m=1)
    route=graph.route('start',5,'end',5,direction_rules={'wrong':{1},'allowed':{1}})
    assert [s['part_id'] for s in route['segments']]==['start','allowed','end']
