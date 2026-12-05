import sys
from pathlib import Path
import pytest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from expanded_motion import restricted_segments, time_movement


def seg(p,a,b):return dict(part_id=p,from_m=a,to_m=b,length_m=abs(b-a))


def test_switch_speed_applies_until_rear_clears_in_both_directions():
    original=[seg('main',0,200),seg('switch',0,20),seg('other',500,300)]
    for rows in (original,[dict(s,from_m=s['to_m'],to_m=s['from_m']) for s in original[::-1]]):
        result=restricted_segments(rows,{'switch'},100,20,4)
        slow=sum(s['length_m'] for s in result if s['speed_cap_m_s']==4)
        assert slow==pytest.approx(120)
        assert sum(s['length_m'] for s in result)==pytest.approx(420)
        assert result[0]['from_m']==rows[0]['from_m']
        assert result[-1]['to_m']==rows[-1]['to_m']
        assert all(s['speed_cap_m_s']==20 for s in result if 'crossover' not in s['speed_restriction_roles'])


def test_empty_reversal_phase_still_costs_preparation():
    movement=dict(phases=[dict(segments=[seg('main',0,100)],pause_before_s=0),
                          dict(segments=[],pause_before_s=120,reverse_before=True)])
    result=time_movement(movement,set(),100,20,4,1,1)
    assert result['motion_seconds']==pytest.approx(20)
    assert result['preparation_seconds']==120
    assert result['planning_seconds']==140


def test_contiguous_geometry_pieces_do_not_force_extra_stops():
    result=time_movement(dict(phases=[dict(segments=[seg('a',0,50),seg('b',0,50)])]),set(),100,20,4,1,1)
    assert result['motion_seconds']==pytest.approx(20)


def test_loop_turn_still_includes_the_approved_terminal_preparation():
    row=dict(phases=[dict(segments=[seg('loop',0,100)],pause_before_s=0)])
    result=time_movement(row,set(),100,20,4,1,1,minimum_preparation_s=120)
    assert result['planning_seconds']==140
    assert result['additional_preparation_s']==120
    assert result['phases'][0]['pause_before_s']==120


def test_final_station_stop_precedes_empty_move_even_when_reversal_is_later():
    row=dict(phases=[dict(segments=[seg('main',0,100)],pause_before_s=0),
                     dict(segments=[],pause_before_s=120)])
    result=time_movement(row,set(),100,20,4,1,1,minimum_preparation_s=120,minimum_initial_pause_s=10)
    assert result['phases'][0]['pause_before_s']==10
    assert result['preparation_seconds']==130
    assert result['planning_seconds']==150


def test_initial_stop_does_not_double_count_terminal_preparation():
    row=dict(phases=[dict(segments=[seg('main',0,100)],pause_before_s=120)])
    result=time_movement(row,set(),100,20,4,1,1,minimum_preparation_s=120,minimum_initial_pause_s=10)
    assert result['preparation_seconds']==120
