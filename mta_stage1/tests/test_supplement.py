import json,sys
from pathlib import Path
import pyarrow.parquet as pq
import pytest
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))
from integrate_supplement import check_partition

def example():
    return dict(year='2026',month='10',day_of_week='Monday',hour_of_day='8',
                origin_station_complex_id='118',destination_station_complex_id='602',estimated_average_ridership='1.25')

def test_partition_prevents_double_counting_l_to_l():
    r=example(); check_partition([r],'origin',118,{118,602})
    with pytest.raises(AssertionError): check_partition([r],'destination',602,{118,602})
    with pytest.raises(AssertionError): check_partition([r,r],'origin',118,{118,602})

def test_bad_demand_is_rejected():
    for key,value in [('hour_of_day','24'),('month','9'),('estimated_average_ridership','-1')]:
        r=example();r[key]=value
        with pytest.raises(AssertionError): check_partition([r],'origin',118,{118})

def test_platform_evidence_does_not_approve_geometry():
    rows=pq.read_table(ROOT/'data/l_platform_lengths_historical.parquet').to_pylist()
    assert len({r['station_id'] for r in rows})==24
    assert all(not r['approved_for_simulation'] and r['source_year']==2008 for r in rows)
    b=[r for r in rows if r['station_id']=='L22']
    assert {(r['platform_label'],r['length_ft']) for r in b}=={('island',546),('Canarsie-bound side',540)}
    assert all(abs(r['length_m']-r['length_ft']*.3048)<1e-9 for r in rows)

def test_station_envelope_coverage_and_counts():
    rows=pq.read_table(ROOT/'data/l_station_envelope_candidates.parquet').to_pylist()
    summary=json.loads((ROOT/'data/supplement_validation.json').read_text())
    assert len(rows)==summary['l_envelope_candidates']
    assert len({r['station_id'] for r in rows})==24
    assert sum(r['station_id']=='L01' for r in rows)>1 # overlapping floors are not separate transfer paths

def test_missing_entry_hours_are_not_filled_with_zero():
    rows=pq.read_table(ROOT/'data/l_complex_entry_coverage.parquet').to_pylist()
    n=pq.read_metadata(ROOT/'data/l_complex_hourly_entries_oct2026.parquet').num_rows
    assert sum(r['hours_present'] for r in rows)==n
    assert sum(r['missing_hours'] for r in rows)==24*744-n>0

def test_next_trip_candidates_preserve_time_and_station_checks():
    trips=pq.read_table(ROOT/'data/l_operating_trip_candidates.parquet').to_pylist()
    links=pq.read_table(ROOT/'data/l_next_trip_link_candidates.parquet').to_pylist()
    assert len(links)==len(trips)
    for r in links:
        assert not r['approved_for_fleet']
        if r['status']=='unique_candidate':
            a,b=trips[r['from_trip_index']],trips[r['next_trip_index']]
            assert a['next_trip_time']==b['first_time'] and a['destination']==b['origin']
            assert a['next_trip_type']==b['trip_type'] and r['terminal_gap_seconds']>=0
    assert any(r['status']=='negative_time_gap' for r in links)
