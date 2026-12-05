from pathlib import Path
import sys
import pytest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from physical_core import Engine,Protection

START=1794805200


def api():
    import importlib.util
    assert importlib.util.find_spec('g_timetable_demo'), 'G timetable adapter is not implemented'
    import g_timetable_demo
    return g_timetable_demo


def test_real_g_calendar_stops_and_shared_directional_tracks():
    data=api().load_g_inputs(START,START+7200)
    assert {t['direction'] for t in data['trips']}=={'N','S'}
    assert len({t['track'] for t in data['trips']})==2
    first=min((t for t in data['trips'] if t['direction']=='S' and t['stops'][0]['departure_s']>=START),key=lambda t:t['stops'][0]['departure_s'])
    assert len(first['stops'])==21
    assert first['stops'][0]['stop_id']=='G22S' and first['stops'][-1]['stop_id']=='F27S'
    assert first['stops'][0]['departure_s']==START+840
    assert next(s for s in first['stops'] if s['stop_id']=='G29S')['departure_s']==START+1260
    assert all(a['position_m']<b['position_m'] for t in data['trips'] for a,b in zip(t['stops'],t['stops'][1:]))
    assert data['walking_seconds']==[180,270,360]
    assert data['transfer_train_movement_allowed'] is False


def test_previous_service_day_supplies_after_midnight_g_trips():
    data=api().load_g_inputs(START,START+7200)
    at_four=[t for t in data['trips'] if t['direction']=='N' and t['stops'][0]['departure_s']==START+240]
    assert len(at_four)==1 and at_four[0]['service_date']=='2026-11-15'
    assert any(t['stops'][0]['departure_s']<START<=t['stops'][-1]['arrival_s'] for t in data['trips'])


@pytest.fixture(scope='module')
def completed_g():
    module=api();data=module.load_g_inputs(START,START+3600)
    e=Engine(Protection({},{}),min(t['stops'][0]['departure_s'] for t in data['trips'])-120,rolling_parts={'placeholder'})
    service=module.GService(e,data);service.initialize();e.run(START+10800)
    return e,service


def test_g_trips_use_physical_motion_and_obey_scheduled_departures(completed_g):
    e,g=completed_g
    assert len(g.records)==len(g.inputs['trips'])
    assert all(r['arrival_s'] is not None for r in g.records.values())
    assert all(s['leg_departure_s']>=s['scheduled_departure_s'] for s in g.stops)
    assert all(m['end_s']>m['motion_start_s'] for m in e.moves)
    assert all(len(t['stops'])-1==sum(s['instance_id']==t['instance_id'] for s in g.stops) for t in g.inputs['trips'])
    assert not e.audit()['occupancy_errors']
    coverage=e.check_body_coverage(5)
    assert not coverage['unprotected_body_samples'] and not coverage['motion_bounds_errors']


def test_g_fleet_is_fixed_and_storage_does_not_block_main_tracks(completed_g):
    e,g=completed_g
    assert set(e.initial_positions)==set(e.positions)==e.completed
    assert all(e.positions[v]==g.storage_positions[v] for v in e.positions)
    assert len(e.positions)==len(g.inputs['trips'])
    assert all(part.startswith('DEMO-G') for part,pos in e.positions.values())
