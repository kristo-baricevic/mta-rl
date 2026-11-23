"""Timing baseline checks: delay propagation, speed selection and input profiles."""
from pathlib import Path
import sys
import pytest
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))
from timetable_baseline import follow_timetable, run_trip

def test_follows_schedule_by_slowing_and_never_departing_early():
    segments=[dict(length_m=1000,speed_cap_m_s=20)]
    fast=follow_timetable(segments,0,0)
    slow=follow_timetable(segments,0,120)
    assert slow['action_fraction']<fast['action_fraction']==1
    assert slow['arrival_s']<=120
    assert slow['arrival_s']>fast['arrival_s']
    result=run_trip([0,120,240],[0,120,240],[segments,segments],ready_s=0,dwell_s=10)
    # There is no departure from the final stop of this trip.
    assert all(a>=s for a,s in zip(result['departures'][:-1],[0,120]))

def test_late_arrival_delays_next_duty_and_preparation_counts_once():
    legs=[[dict(length_m=1000,speed_cap_m_s=10)]]
    first=run_trip([0,50],[0,50],legs,ready_s=0,dwell_s=10)
    assert first['arrivals'][-1]>50
    second=run_trip([170,300],[170,300],legs,ready_s=first['arrivals'][-1]+120,dwell_s=10)
    assert second['departures'][0]==pytest.approx(first['arrivals'][-1]+120)

def test_final_arrival_has_no_extra_station_wait():
    result=run_trip([0,20],[0,20],[[dict(length_m=50,speed_cap_m_s=20)]],ready_s=0,dwell_s=10)
    assert result['departures'][-1]==result['arrivals'][-1]

def test_profile_changes_crossover_and_not_storage_or_preparation():
    import json
    import pyarrow.parquet as pq
    base=pq.read_table(ROOT/'data/l_research_movements.parquet').to_pylist()
    comparison=pq.read_table(ROOT/'data/l_research_movements_15mph.parquet').to_pylist()
    for a,b in zip(base,comparison):
        assert a['movement_id']==b['movement_id']
        for pa,pb in zip(a['phases'],b['phases']):
            assert pa['pause_before_s']==pb['pause_before_s']
            for sa,sb in zip(pa['segments'],pb['segments']):
                assert sa['length_m']==sb['length_m']
                assert sa['speed_cap_m_s']<=sb['speed_cap_m_s']
                if sa['speed_restriction_roles']==['crossover']:
                    assert sa['speed_cap_m_s']==4.4704
                    assert sb['speed_cap_m_s']==6.7056
                if sa['speed_restriction_roles']==['storage']:
                    assert sa['speed_cap_m_s']==sb['speed_cap_m_s']==5
    config=json.loads((ROOT/'configs/l_speed_profiles.json').read_text())
    assert all(config[n]['terminal_preparation_s']==120 for n in ['base_10mph','comparison_15mph'])
    assert all(not p['verified_local_speed'] for p in config.values())

def test_speed_profiles_tag_every_connector_and_preserve_the_same_fleet():
    import pyarrow.parquet as pq
    base=pq.read_table(ROOT/'data/l_research_movements.parquet').to_pylist()
    for move in base:
        for phase in move['phases']:
            for s in phase['segments']:
                if '_Q' in s['part_id'] or '-Q-Q' in s['part_id']:
                    assert 'crossover' in s['speed_restriction_roles']
                    assert s['speed_cap_m_s']==4.4704

def test_real_day_carries_vehicle_identity_and_pairs_track_assignments():
    from timetable_baseline import run
    import pyarrow.parquet as pq
    summaries=[run(p,1,1) for p in ['base_10mph','comparison_15mph']]
    runs=[pq.read_table(ROOT/'baseline_results'/f'{p}_1day_berth1/trips.parquet').to_pylist() for p in ['base_10mph','comparison_15mph']]
    assert summaries[0]['requested_trips']==summaries[1]['requested_trips']==554
    assert len(runs[0])==len(runs[1])
    for a,b in zip(*runs):
        assert (a['instance_id'],a['vehicle_id'],a['arrival_berth'],a['departure_berth'])==(b['instance_id'],b['vehicle_id'],b['arrival_berth'],b['departure_berth'])
    for rows in runs:
        state={}
        for r in rows:
            assert r['actual_departure_utc_s']>=r['requested_departure_utc_s']
            if r['vehicle_id'] in state:
                previous=state[r['vehicle_id']]
                assert r['actual_departure_utc_s']>=previous['actual_arrival_utc_s']+120
                if r['origin']==previous['destination'] and r['origin'] in ['L01','L29']:
                    assert r['departure_berth']==previous['arrival_berth']
            state[r['vehicle_id']]=r
        assert len(state)==25
