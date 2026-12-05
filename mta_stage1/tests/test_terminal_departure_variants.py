import sys
from pathlib import Path
from shapely.geometry import LineString
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from expanded_connectors import ContactGraph
from expanded_movements import MovementPlanner
from terminal_departure_variants import DepartureCorridor, departure_variant, outside_terminal


def test_terminal_train_reverses_once_then_joins_outbound_track():
    graph=ContactGraph({'in':LineString([(0,0),(1000,0)]),'out':LineString([(0,10),(1000,10)]),
                        'switch':LineString([(700,10),(800,0)])},unit_m=1.)
    planner=MovementPlanner(graph)
    a=dict(platform_id='101N',part_id='in',centre_m=900,direction=1)
    b=dict(platform_id='101S',part_id='out',centre_m=900,direction=-1)
    next_stop=dict(platform_id='102S',part_id='out',centre_m=500,direction=-1)
    result=departure_variant(planner,a,b,next_stop,train_length=100,margin=25,preparation_s=120,max_distance_m=1000)
    assert result['preparation_seconds']==120
    assert result['departure_position']['part_id']=='in'
    segments=result['first_leg']['phases'][0]['segments']
    assert [s['part_id'] for s in segments]==['in','switch','out']
    assert segments[-1]['from_m']==700 and segments[-1]['to_m']==500
    assert result['first_leg']['reversals']==0


def test_passenger_transfer_does_not_make_a_terminal_berth():
    graph=ContactGraph({'a':LineString([(0,0),(1000,0)])},unit_m=1.)
    planner=MovementPlanner(graph)
    a=dict(platform_id='101N',part_id='a',centre_m=800,direction=1)
    b=dict(a,platform_id='102S',direction=-1)
    assert departure_variant(planner,a,b,dict(b,centre_m=200),train_length=100,margin=25,
                             preparation_s=120,max_distance_m=1000) is None


def test_shorter_invalid_crossover_does_not_hide_a_valid_path_to_the_same_track():
    graph = ContactGraph({
        'in': LineString([(0,0),(1000,0)]), 'out': LineString([(0,10),(1000,10)]),
        'short': LineString([(800,0),(700,10)]),
        'allowed': LineString([(800,0),(748,8),(700,10)]),
    }, unit_m=1.)
    planner = MovementPlanner(graph)
    arrival = dict(platform_id='101N',part_id='in',centre_m=900,direction=1)
    departure = dict(platform_id='101S',part_id='out',centre_m=900,direction=-1)
    stop = dict(departure,platform_id='103S',centre_m=500)
    leg = [dict(part_id='out',from_m=900,to_m=500)]
    terminal = {'in':[(700,1000)],'out':[(700,1000)],'allowed':[(0,max(graph.cuts['allowed']))]}
    def search(corridor, limit=1000):
        return departure_variant(planner,arrival,departure,stop,train_length=100,margin=25,
                                 preparation_s=120,max_distance_m=limit,corridor=corridor)
    short = search(None)['first_leg']
    corridor = DepartureCorridor(leg,terminal)
    valid = search(corridor)['first_leg']
    assert valid['length_m']>short['length_m']
    segments = valid['phases'][0]['segments']
    assert [s['part_id'] for s in segments]==['in','allowed','out']
    assert outside_terminal(segments,terminal)==outside_terminal(leg,terminal)
    assert search(corridor,short['length_m']+1e-6) is None
    assert search(DepartureCorridor(leg+leg,terminal)) is None
