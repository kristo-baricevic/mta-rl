from pathlib import Path
import json,sys,math
import pyarrow.parquet as pq
import pytest
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))
from review_l_operations import minimum_run_seconds,train_id_start,resolve_links
from integrate_supplement import save

def test_motion_bound_triangular_and_cruise():
    assert math.isclose(minimum_run_seconds(100,20,1,1),20)
    assert math.isclose(minimum_run_seconds(1000,20,1,1),70)

def test_train_id_clock_half_minutes_and_next_day():
    assert train_id_start('RL 0752+ MYK/MYK','2026-08-17T00:00:00.000')=='2026-08-17T07:52:30.000'
    assert train_id_start('0L 2510  8AV/RPY','2026-08-17T00:00:00.000')=='2026-08-18T01:10:00.000'
    assert train_id_start('0L 2599  8AV/RPY','2026-08-17T00:00:00.000') is None

def trip(start,end,origin,dest,next_time=None):
    return dict(service_date='2026-08-17T00:00:00.000',train_id='0L 2300  8AV/RPY',
        first_time=start,last_time=end,origin=origin,destination=dest,trip_type='0',
        next_trip_type='0',next_trip_time=next_time)

def test_rollover_requires_unique_time_type_and_station():
    a=trip('2026-08-17T23:00:00.000','2026-08-17T23:50:00.000','L01','L29','2026-08-17T00:05:00.000')
    b=trip('2026-08-18T00:05:00.000','2026-08-18T00:45:00.000','L29','L01')
    ts,links=resolve_links([a.copy(),b.copy()])
    assert links[0]['status']=='matched_inferred_rollover' and links[0]['added_days']==1
    assert ts[0]['next_trip_time']==a['next_trip_time']
    assert resolve_links([a.copy(),b.copy(),b.copy()])[1][0]['status']=='ambiguous'
    wrong=b.copy();wrong['origin']='L28'
    assert resolve_links([a.copy(),wrong])[1][0]['status']=='unresolved_rollover'

def test_missing_end_does_not_become_verified_link():
    a=trip('2026-08-17T23:00:00.000',None,'L01','L29','2026-08-18T00:05:00.000')
    b=trip('2026-08-18T00:05:00.000','2026-08-18T00:45:00.000','L29','L01')
    assert resolve_links([a,b])[1][0]['status']=='missing_trip_end_time'

def test_impossible_trip_time_is_rejected():
    a=trip('2026-08-17T23:00:00.000','2026-08-17T22:00:00.000','L01','L29')
    with pytest.raises(AssertionError,match='ends before'):
        resolve_links([a])

def test_complete_L_values_do_not_fill_expanded_vehicle_settings():
    a=json.loads((ROOT/'configs/assumptions.json').read_text())
    assert all(p['value'] is not None and p['low']<=p['value']<=p['high'] for p in a['parameters'] if p['scope']=='L_vehicle')
    assert all(p['value'] is None for p in a['parameters'] if p['scope']=='expanded_per_vehicle_class')
    assert a['status']=='incomplete_do_not_simulate'

def test_empty_audit_removes_stale_csv(tmp_path):
    save(tmp_path,'failures',[{'failure':'old'}],True)
    save(tmp_path,'failures',[],True)
    assert not (tmp_path/'failures.csv').exists()
    assert pq.read_metadata(tmp_path/'failures.parquet').num_rows==0

def test_platforms_fit_on_correct_tracks_without_becoming_surveys():
    rows=pq.read_table(ROOT/'data/l_review_platforms.parquet').to_pylist()
    assert len(rows)==48 and len({r['platform_id'] for r in rows})==48
    tracks={r['physical_route_id']:r['length_m'] for r in pq.read_table(ROOT/'data/l_track_parts.parquet').to_pylist()}
    for r in rows:
        assert r['physical_route_id']==('BMT-Q-2' if r['direction']=='N' else 'BMT-Q-1')
        assert -1e-8<=r['platform_start_m']<r['platform_end_m']<=tracks[r['physical_route_id']]+1e-8
        assert r['length_m']>=155
        assert not r['current_geometry_confirmed']

def test_full_pattern_coverage_and_no_invented_switch_permissions():
    paths=pq.read_table(ROOT/'data/l_review_paths.parquet').to_pylist()
    assert sorted(len(r['platform_ids']) for r in paths)==[14,14,23,24,24]
    assert all(len(r['section_ids'])==len(r['platform_ids'])-1 for r in paths)
    assert all(not r['complete_operating_path'] for r in paths)
    for name in ['l_review_connector_contacts','l_review_required_movements']:
        assert all(not r['train_movement_enabled'] for r in pq.read_table(ROOT/f'data/{name}.parquet').to_pylist())

def test_chain_fragments_cover_trips_once_without_fleet_claim():
    rows=pq.read_table(ROOT/'data/l_review_train_chain_fragments.parquet').to_pylist()
    n=pq.read_metadata(ROOT/'data/l_review_august_trips.parquet').num_rows
    ids=[i for r in rows for i in r['trip_indices']]
    assert len(ids)==len(set(ids))==n
    assert all(not r['complete_vehicle_assignment'] for r in rows)

def test_sensitivity_does_not_claim_timetable_simulation():
    s=json.loads((ROOT/'data/l_operating_review.json').read_text())
    assert s['templates_checked']==1498 and s['timetable_intervals_failing']==0
    cases=pq.read_table(ROOT/'data/l_review_stop_time_sensitivity.parquet').to_pylist()
    assert next(r for r in cases if r['minimum_stop_s']==20)['failing_intervals']>0
    assert not s['simulation_ready']
    followup=json.loads((ROOT/'data/l_completion.json').read_text())
    assert followup['L_operating_input_definition_complete'] and not followup['L_simulator_verified']
    assert not s['completion_checks']['simulated_baseline_verified']
