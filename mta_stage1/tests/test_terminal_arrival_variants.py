import sys
from pathlib import Path
from shapely.geometry import LineString

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from expanded_connectors import ContactGraph
from expanded_movements import MovementPlanner
from terminal_arrival_variants import arrival_variant
from terminal_departure_variants import DepartureCorridor, outside_terminal


def test_arrival_variant_crosses_into_opposite_terminal_berth_without_reversal():
    graph = ContactGraph({
        'in': LineString([(0, 0), (1000, 0)]),
        'out': LineString([(0, 10), (1000, 10)]),
        'switch': LineString([(700, 0), (800, 10)]),
    }, unit_m=1.)
    planner = MovementPlanner(graph)
    prev_stop = dict(platform_id='E02S', part_id='in', centre_m=200, direction=1)
    arr_berth = dict(platform_id='E01S', part_id='in', centre_m=900, direction=1)
    dep_berth = dict(platform_id='E01N', part_id='out', centre_m=900, direction=-1)
    leg = [dict(part_id='in', from_m=200, to_m=900)]
    terminal = {'in': [(650, 1000)], 'out': [(650, 1000)], 'switch': [(0, max(graph.cuts['switch']))]}
    corridor = DepartureCorridor(leg, terminal)
    result = arrival_variant(
        planner, prev_stop, arr_berth, dep_berth,
        train_length=100, margin=25, max_distance_m=1000, corridor=corridor,
    )
    assert result is not None
    assert result['final_leg']['reversals'] == 0
    assert result['physical_berth_target'] == 'E01N'
    segments = result['final_leg']['phases'][0]['segments']
    assert [s['part_id'] for s in segments] == ['in', 'switch', 'out']
    assert segments[-1]['to_m'] == 900
    assert outside_terminal(segments, terminal) == outside_terminal(leg, terminal)


def test_arrival_variant_rejects_same_track_or_different_station():
    graph = ContactGraph({'in': LineString([(0, 0), (1000, 0)])}, unit_m=1.)
    planner = MovementPlanner(graph)
    prev_stop = dict(platform_id='E02S', part_id='in', centre_m=200, direction=1)
    arr_berth = dict(platform_id='E01S', part_id='in', centre_m=900, direction=1)
    same_track = dict(platform_id='E01N', part_id='in', centre_m=900, direction=-1)
    other_station = dict(platform_id='E03N', part_id='out', centre_m=900, direction=-1)
    assert arrival_variant(planner, prev_stop, arr_berth, same_track,
                           train_length=100, margin=25, max_distance_m=1000) is None
    assert arrival_variant(planner, prev_stop, arr_berth, other_station,
                           train_length=100, margin=25, max_distance_m=1000) is None


def test_two_berth_terminal_routes_second_train_to_open_departure_berth():
    from expanded_coordination import ExpandedCoordinator
    from expanded_rolling import ExpandedRolling
    from physical_core import Engine, Protection, Task

    def seg(part, a, b):
        return dict(part_id=part, from_m=a, to_m=b, length_m=abs(b - a), speed_cap_m_s=10)

    groups = {
        'xover': dict(
            parts=['xover'],
            mainline_intervals_m={'in': [700, 800], 'out': [700, 800]},
            separate_parallel_tracks=True,
            connector_lanes={'xover': ['in', 'out']},
        )
    }
    p = Protection({'in': 1200, 'out': 1200, 'xover': 100}, groups, length=100)
    e = Engine(p, 0, rolling_parts={'in', 'out', 'xover'})
    e.rolling = ExpandedRolling(e, {'in', 'out', 'xover'}, {'t1', 't2', 't3'})
    e.coordinator = ExpandedCoordinator(
        e, {'t1', 't2', 't3'},
        directions={'in': {1}, 'out': {-1}},
        reversal_spans={'in': [(650, 1200)], 'out': [(650, 1200)]},
    )
    def dep_from_0(end_m):
        return [dict(segments=[seg('in', 1000, 800), seg('xover', 100, 0), seg('out', 700, end_m)])]

    def dep_from_1(end_m):
        return [dict(segments=[seg('out', 1000, end_m)])]

    choices = {}

    def train(name, start_m, start_t, dep_t, end_m):
        b0 = [dict(segments=[seg('in', start_m, 1000)])]
        b1 = [dict(segments=[seg('in', start_m, 700), seg('xover', 0, 100), seg('out', 800, 1000)])]
        res = yield Task(f'service:{name}:0', [b0, b1], start_t)
        choices[name] = res['choice']
        dep = dep_from_1(end_m) if res['choice'] == 1 else dep_from_0(end_m)
        yield Task(f'service:{name}:1', [dep], max(e.now + 60, dep_t))

    # t1 arrives on Berth 0 and waits until t=500 to depart.
    # t2 arrives at t=150 and must pull into open Berth 1 immediately without waiting for t1.
    # t3 arrives at t=250 while both berths are occupied, waits, then enters Berth 1 after t2 leaves.
    e.add('t1', train('t1', 450, 0, 500, 350), 'in', 450)
    e.add('t2', train('t2', 250, 150, 350, 100), 'in', 250)
    e.add('t3', train('t3', 50, 250, 700, 550), 'in', 50)
    e.run(300)
    assert choices['t1'] == 0
    assert choices['t2'] == 1
    assert 't3' not in choices
    assert e.positions['t1'] == ('in', 1000)
    assert e.positions['t2'] == ('out', 1000)
    assert e.positions['t3'] == ('in', 50)
    e.run(1200)
    assert choices['t3'] == 1
    assert e.completed == {'t1', 't2', 't3'}
    assert not e.audit()['occupancy_errors']
    assert not e.check_body_coverage()['unprotected_body_samples']
    assert not e.rolling.speed_errors

