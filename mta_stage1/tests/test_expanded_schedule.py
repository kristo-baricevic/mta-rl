import sys
from pathlib import Path
import pytest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))


def test_short_routing_window_cannot_pass_as_a_seven_day_input(tmp_path):
    import json
    from assign_demand_routes import build
    schedule=tmp_path/'schedule';schedule.mkdir()
    (schedule/'inputs.json').write_text(json.dumps(dict(approved_for_route_assignment=True,start_s=0,end_s=26*3600)))
    with pytest.raises(ValueError,match='study window'):
        build(schedule,tmp_path/'demand',tmp_path/'output',study_days=7)


def test_study_window_rejects_new_trips_during_the_finish_period():
    from expanded_schedule import require_study_window
    settings=dict(start_s=100,end_s=100+7*86400)
    good=[dict(stops=[dict(departure_s=90,arrival_s=90),dict(arrival_s=120,departure_s=120)])]
    require_study_window(settings,good,start_s=100,service_end_s=settings['end_s'])
    late=[dict(stops=[dict(departure_s=settings['end_s'],arrival_s=settings['end_s'])])]
    with pytest.raises(ValueError,match='finish period'):
        require_study_window(settings,late,start_s=100,service_end_s=settings['end_s'])


def test_walking_links_preserve_direction_and_never_create_train_movements():
    from expanded_schedule import platform_walks
    platforms={'aN','aS','bN','bS','cN'}
    transfers=[dict(from_stop_id='a',to_stop_id='b',transfer_type='2',min_transfer_time='180'),
        dict(from_stop_id='b',to_stop_id='c',transfer_type='3',min_transfer_time='180')]
    links=platform_walks(platforms,transfers,1.5)
    assert len(links)==4
    assert all(x['from_platform'].startswith('a') and x['to_platform'].startswith('b') for x in links)
    assert all(x['walking_s']==270 and not x['train_movement_allowed'] for x in links)


def test_undeclared_walking_time_blocks_the_input_instead_of_defaulting():
    import pytest
    from expanded_schedule import platform_walks
    with pytest.raises(ValueError,match='walking'):
        platform_walks({'aN','bN'},[dict(from_stop_id='a',to_stop_id='b',transfer_type='0',min_transfer_time='')],1.5)


def test_zero_source_minimum_cannot_make_opposite_platforms_instantaneous():
    import pytest
    from expanded_schedule import platform_walks
    rows=[dict(from_stop_id='a',to_stop_id='a',transfer_type='2',min_transfer_time='0')]
    with pytest.raises(ValueError,match='zero'):
        platform_walks({'aN','aS'},rows,1.5)
    links=platform_walks({'aN','aS'},rows,1.5,zero_minimum_walk_s=180)
    assert len(links)==2
    assert all(r['walking_s']==270 and r['source_minimum_s']==0 for r in links)
    assert platform_walks({'aN'},rows,1.5)==[]


def test_walking_comparisons_preserve_the_source_minimum():
    from expanded_schedule import platform_walks
    records=[dict(from_stop_id='a',to_stop_id='a',transfer_type='2',min_transfer_time='0'),
        dict(from_stop_id='a',to_stop_id='b',transfer_type='2',min_transfer_time='300')]
    for multiplier,zero,positive in ((1,180,300),(1.5,270,450),(2,360,600)):
        rows=platform_walks({'aN','aS','bN'},records,multiplier,zero_minimum_walk_s=180)
        assert {r['walking_s'] for r in rows if r['source_minimum_s']==0}=={zero}
        assert {r['walking_s'] for r in rows if r['source_minimum_s']==300}=={positive}
        assert all(r['walking_low_s']==180 and r['walking_high_s']==360 for r in rows if r['source_minimum_s']==0)


def test_real_calendar_carry_in_and_three_transfer_journey():
    from expanded_schedule import load_schedule
    from passenger_routes import assign_routes
    from data_core import SERVICES
    from datetime import datetime
    stamp=lambda text:datetime.fromisoformat(text).timestamp()
    start=stamp('2026-11-16T00:00:00-05:00');end=stamp('2026-11-17T02:00:00-05:00')
    data=load_schedule(start,end,zero_minimum_walk_s=180)
    assert {t['service'] for t in data['trips']}==set(SERVICES)
    assert any(t['service_date']=='2026-11-15' for t in data['trips'])
    assert all(t['stops'][0]['departure_s']<end and t['stops'][-1]['arrival_s']>=start for t in data['trips'])
    complexes=data['platform_complexes']
    result=assign_routes(data['trips'],complexes,data['walking_links'],[dict(id='real',count=1,
        arrival_s=stamp('2026-11-16T08:00:00-05:00'),origin=complexes['101S'],destination=complexes['G26S'])])
    assert result['ready'] and result['assigned_passengers']==1
    assert len(result['journeys'][0]['legs'])>=3
