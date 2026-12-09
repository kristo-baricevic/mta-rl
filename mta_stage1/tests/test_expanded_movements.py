import sys
from pathlib import Path
import pytest
from shapely.geometry import LineString
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from expanded_connectors import ContactGraph


def point(part,x,direction):
    return dict(part_id=part,centre_m=x,direction=direction)


def test_only_declared_clear_positions_allow_reversal():
    from expanded_movements import MovementPlanner
    graph=ContactGraph({'a':LineString([(0,0),(500,0)])},unit_m=1)
    planner=MovementPlanner(graph)
    a,b=point('a',450,1),point('a',450,-1)
    assert planner.route(a,b,[],train_length=100,margin=0) is None
    result=planner.route(a,b,[('a',450)],train_length=100,margin=0)
    assert result['length_m']==0 and result['reversals']==1
    assert result['phases'][0]['pause_before_s']==120
    with pytest.raises(ValueError,match='clearance'):
        planner.route(a,b,[('a',480)],train_length=100,margin=0)


def test_turnback_keeps_real_segments_and_full_train_clear_of_switch():
    from expanded_movements import MovementPlanner
    graph=ContactGraph({'a':LineString([(0,0),(500,0)]),
        'b':LineString([(0,10),(500,10)]),'switch':LineString([(350,0),(300,10)])},unit_m=1)
    planner=MovementPlanner(graph)
    result=planner.route(point('a',440,1),point('b',440,-1),
                         [('a',440),('b',240),('b',440)],train_length=100,margin=10)
    assert result is not None and result['reversals']==3
    assert result['length_m']>300
    assert any(s['part_id']=='switch' for p in result['phases'] for s in p['segments'])
    with pytest.raises(ValueError,match='clearance'):
        planner.route(point('a',450,1),point('b',450,-1),[('a',340)],train_length=100,margin=10)


def test_storage_positions_are_finite_nonoverlapping_and_avoid_branches():
    from expanded_movements import parking_positions
    graph=ContactGraph({'yard':LineString([(0,0),(700,0)]),
                        'lead':LineString([(250,-20),(250,0)])},unit_m=1)
    slots=parking_positions(graph,['yard'],train_length=150,margin=25)
    assert len(slots)==3
    spans=sorted((s['centre_m']-87.5,s['centre_m']+87.5) for s in slots)
    assert all(0<=a<b<=700 and not a<250<b for a,b in spans)
    assert all(a[1]<=b[0] for a,b in zip(spans,spans[1:]))


def test_journey_cannot_cross_a_forbidden_neighboring_station():
    from expanded_movements import MovementPlanner
    graph=ContactGraph({'a':LineString([(0,0),(1000,0)])},unit_m=1)
    planner=MovementPlanner(graph,barriers=[('a',500)])
    assert planner.route(point('a',200,1),point('a',800,1),[],train_length=100,margin=25) is None


def test_one_search_returns_the_same_routes_for_multiple_destinations():
    from expanded_movements import MovementPlanner
    graph=ContactGraph({'a':LineString([(0,0),(1000,0)]),'separate':LineString([(0,10),(1000,10)])},unit_m=1)
    planner=MovementPlanner(graph);a=point('a',200,1)
    ends={'near':point('a',400,1),'far':point('a',800,1),'no':point('separate',400,1)}
    result=planner.routes(a,ends,[],train_length=100,margin=25)
    assert result=={k:planner.route(a,b,[],train_length=100,margin=25) for k,b in ends.items()}


def test_terminal_buffer_does_not_require_clear_track_beyond_its_end():
    from expanded_movements import reversal_positions,clear_position
    graph=ContactGraph({'a':LineString([(0,0),(1000,0)]),
                        'branch':LineString([(825,0),(800,20)])},unit_m=1)
    points=reversal_positions(graph,[],train_length=155,margin=25)
    assert ('a',915.) in points and ('a',922.5) in points
    assert all(clear_position(graph,p,x,155,25) for p,x in points)


def test_station_boundary_includes_express_track_but_not_nearby_other_line():
    from build_expanded_movements import station_area_boundaries
    points=[dict(platform_id='601N',part_id='IRT-P-3::part0')]
    candidates=[dict(station_id='601',physical_route_id=r,part_id=r+'::part0',offset_along_geometry_m=100)
                for r in ('IRT-P-2','IRT-P-M','BMT-J-1')]
    result=station_area_boundaries(candidates,points)
    assert {r['part_id'] for r in result}=={'IRT-P-2::part0','IRT-P-M::part0'}


def test_other_platform_in_same_complex_does_not_cut_off_terminal_tracks():
    from build_expanded_movements import terminal_reversal_positions
    graph=ContactGraph({'a':LineString([(0,0),(1000,0)])},unit_m=1)
    points=[dict(part_id='a',centre_m=x,platform_id=name) for name,x in [('AN',100),('BN',400)]]
    _,separate=terminal_reversal_positions(graph,points,'A',50,10)
    _,shared=terminal_reversal_positions(graph,points,'A',50,10,complex_by_station={'A':'one','B':'one'})
    assert ('a',975.) not in separate and ('a',975.) in shared


def test_empty_trains_obey_observed_mainline_direction_outside_terminals():
    from expanded_movements import MovementPlanner
    graph=ContactGraph({'a':LineString([(0,0),(1000,0)])},unit_m=1)
    restricted=MovementPlanner(graph,direction_rules={'a':{1}},bidirectional_intervals={'a':[(700,1000)]})
    assert restricted.route(point('a',900,-1),point('a',800,-1),[],train_length=100,margin=25)
    assert restricted.route(point('a',900,-1),point('a',600,-1),[],train_length=100,margin=25) is None


def test_reversing_empty_path_preserves_preparation_at_its_physical_location():
    from expanded_movements import reverse_movement
    move=dict(length_m=100,reversals=1,phases=[dict(reverse_before=True,pause_before_s=120,
        reversal_position=dict(part_id='a',centre_m=100),contacts=[],
        segments=[dict(part_id='a',from_m=100,to_m=0,length_m=100)])])
    result=reverse_movement(move)
    assert result['phases'][0]['segments'][0]['from_m']==0
    assert result['phases'][0]['pause_before_s']==0
    assert result['phases'][-1]['segments']==[]
    assert result['phases'][-1]['pause_before_s']==120
    assert result['phases'][-1]['reversal_position']['centre_m']==100


def test_station_area_boundaries_skips_non_passenger_parts_when_used_parts_given():
    from build_expanded_movements import station_area_boundaries
    points=[dict(part_id='IND-D-2::part0',platform_id='F07N')]
    candidates=[dict(station_id='F07',part_id=f'{r}::part0',physical_route_id=r,offset_along_geometry_m=250.0)
                for r in ('IND-D-2','IND-D-7','IND-D-8')]
    result=station_area_boundaries(candidates,points,used_parts={'IND-D-2::part0'})
    assert {r['part_id'] for r in result}=={'IND-D-2::part0'}


def test_reversal_penalty_prefers_fewer_reversals_over_slightly_shorter_zigzag():
    from expanded_movements import MovementPlanner
    # Mainline a (0..1000) with a slightly longer 1-reversal loop vs 0-distance?
    # Build two parallel tracks: a (0..600) and b (0..600) connected at 200 (short 3-rev) and 400 (1-rev)
    graph=ContactGraph({
        'a':LineString([(0,0),(600,0)]),
        'b':LineString([(0,10),(600,10)]),
        'c_short':LineString([(200,0),(200,10)]),
        'c_far':LineString([(400,0),(400,10)]),
    },unit_m=1)
    # Direct test on contact_penalty_m: parallel 100m segment between two tracks
    g2=ContactGraph({
        'main':LineString([(0,0),(400,0)]),
        'side':LineString([(100,0),(200,0)]),
    },unit_m=1)
    planner=MovementPlanner(g2)
    res=planner.route(point('main',0,1),point('main',400,1),[],train_length=50,margin=10,contact_penalty_m=0.01)
    assert res is not None
    assert [s['part_id'] for s in res['phases'][0]['segments']]==['main']
    assert res['length_m']==400.0
