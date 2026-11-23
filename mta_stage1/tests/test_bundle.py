"""Checks on the actual archived-data build (run after build_inputs.py)."""
import json
from pathlib import Path
import pyarrow.parquet as pq
ROOT=Path(__file__).resolve().parents[1]/'data'

def test_l_coverage():
    p=ROOT/'coverage.json'
    assert p.exists(), 'Build has not produced coverage yet'
    c=json.loads(p.read_text())
    assert c['l_station_count']==24
    assert c['l_direction_counts']=={'0':24,'1':24}
    assert set(c['services'])==set('L A C E F M G J Z N Q R W 1 2 3 4 5 6'.split())
    assert set(c['direct_l_connected_services'])==set('A C E F M G J Z N Q R W 1 2 3 4 5 6'.split())

def test_physical_parts_and_passenger_links_stay_separate():
    p=ROOT/'l_track_parts.parquet'
    assert p.exists(), 'Track parts have not been built'
    rows=pq.read_table(p).to_pylist()
    layup=[r for r in rows if r['physical_route_id']=='BMT-Q-3/4']
    assert len(layup)==2
    assert 740<sum(r['length_m'] for r in layup)<745
    links=pq.read_table(ROOT/'direct_l_transfers.parquet').to_pylist()
    assert len(links)==20
    assert all(r['link_kind']=='passenger_only' and not r['train_movement_allowed'] for r in links)
    assert any(r['from_station']=='L26' and r['to_station']=='254' for r in links)

def test_schedule_integrity_and_date_keys():
    p=ROOT/'validation.json'
    assert p.exists(), 'Schedule checks have not been built'
    v=json.loads(p.read_text())
    assert not v['schedule_errors']
    rows=pq.read_table(ROOT/'trip_instances_28day.parquet').to_pylist()
    assert len({r['instance_id'] for r in rows})==len(rows)
    assert len({r['service_date'] for r in rows})==28
    assert any(r['source_route_id']=='6X' for r in rows)
    assert any(r['source_route_id']=='FX' for r in rows)
    # Thanksgiving must use the exception's Sunday service, not Thursday service.
    assert {r['service_id'] for r in rows if r['service_date']=='2026-11-26'}=={'Sunday'}

def test_readiness_never_hides_missing_movements():
    p=ROOT/'validation.json'
    assert p.exists(), 'Readiness report absent'
    v=json.loads(p.read_text())
    assert v['simulation_ready'] is False
    assert v['blocking_items']
    assert all(not r['approved_for_train_movement'] for r in pq.read_table(ROOT/'endpoint_candidates.parquet').to_pylist())

def test_l_stop_order_follows_continuous_main_tracks():
    p=ROOT/'l_path_candidates.parquet'
    assert p.exists(), 'No ordered station-to-track path audit'
    rows=pq.read_table(p).to_pylist()
    assert len(rows)==10  # Five scheduled L patterns, two possible main tracks each.
    assert all(r['station_order_monotonic'] and r['all_stations_present'] for r in rows)
    assert all(not r['approved_for_simulation'] for r in rows)

def test_native_geometry_keeps_measures_and_known_units():
    import shapely
    rows=pq.read_table(ROOT/'l_track_parts.parquet').to_pylist()
    assert all(shapely.from_wkb(r['wkb_native']).has_m for r in rows)
    assert all(abs(shapely.from_wkb(r['wkb_native']).length*1200/3937-r['length_m'])<1e-8 for r in rows)

