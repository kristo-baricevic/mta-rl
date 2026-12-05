import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))


def point(part,offset,direction=1):
    return dict(part_id=part,centre_m=offset,direction=direction)


def test_choose_connected_alternative_and_keep_direction_between_stations():
    from expanded_connectors import ContactGraph
    from prescribed_routes import PrescribedRoutes
    from shapely.geometry import LineString
    graph=ContactGraph({'a':LineString([(0,0),(100,0)]),
                        'b':LineString([(100,0),(200,0)]),
                        'wrong':LineString([(0,10),(200,10)])},unit_m=1)
    planner=PrescribedRoutes(graph)
    result=planner.solve([[point('a',10)], [point('wrong',50),point('a',50)], [point('b',90)]],[100,150])
    assert result['length_m']==180
    assert [p['part_id'] for p in result['points']]==['a','a','b']
    assert planner.solve([[point('a',10)], [point('a',50)], [point('a',20,-1)]],[100,100]) is None


def test_prescribed_nonstopping_control_points_cannot_be_skipped():
    from expanded_connectors import ContactGraph
    from prescribed_routes import PrescribedRoutes
    from shapely.geometry import LineString
    graph=ContactGraph({'a':LineString([(0,0),(100,0)]),
                        'other':LineString([(0,10),(100,10)])},unit_m=1)
    planner=PrescribedRoutes(graph)
    start,end=point('a',10),point('a',90)
    assert planner.connect(start,end,[[point('other',50)]],100) is None
    result=planner.connect(start,end,[[point('a',50)]],80)
    assert result['length_m']==80
    assert planner.connect(start,end,[[point('a',50)]],79) is None


def test_unlocated_working_points_still_require_the_named_tracks_in_order():
    from prescribed_routes import follows_track_sequence
    route={'segments':[{'part_id':p} for p in ('a','switch','b','c')]}
    assert follows_track_sequence(route,[{'a'}, {'a'}, {'b'}, {'c'}])
    assert not follows_track_sequence(route,[{'c'}, {'b'}])
    assert not follows_track_sequence(route,[{'other'}])
    assert not follows_track_sequence(route,[set()])
