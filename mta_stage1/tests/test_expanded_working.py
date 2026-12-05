"""Working schedules distinguish passenger services, paths, and fleet evidence."""
import sys
from pathlib import Path
import pytest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))


def sample():
    common=dict(service_date='2026-08-17T00:00:00.000',line='N',trip_line='W',
        train_id='0W 0800  AAA/BBB',trip_type='0',schedule_file_number='1',supplement_schedule_number='0',
        direction='S',origin_gtfs_stop_id='A',destination_gtfs_stop_id='B',next_trip_type='R',
        next_trip_time='2026-08-17T08:22:00.000',path_id='W..S01R')
    return [dict(common,stop_order='1',gtfs_stop_id='A',track='G1',revenue_service='1',departure_time='2026-08-17T08:00:00.000'),
        dict(common,stop_order='2',gtfs_stop_id='JUNCTION',track='G1',revenue_service='0',departure_time='2026-08-17T08:10:00.000'),
        dict(common,stop_order='3',gtfs_stop_id='B',track='G1',revenue_service='1',arrival_time='2026-08-17T08:20:00.000')]


def test_service_alias_and_nonstation_records_remain_distinct():
    from expanded_working import summarize
    result=summarize(sample(),{'A','B'})
    t=result['trips'][0]
    assert t['service']=='W' and t['line']=='N'
    assert t['passenger_stops']==['A','B']
    assert t['locations']==['A','JUNCTION','B']
    assert next(r for r in result['track_usage'] if r['station_id']=='JUNCTION')['location_kind']=='nonstation_operating_point'
    assert t['next_trip_type']=='R' and not t['fleet_approved']


def test_different_supplements_are_not_merged_into_one_train():
    from expanded_working import summarize
    a=sample();b=[dict(r,supplement_schedule_number='2') for r in a]
    assert len(summarize(a+b,{'A','B'})['trips'])==2


def test_duplicate_stop_order_fails_instead_of_silently_merging():
    from expanded_working import summarize
    with pytest.raises(ValueError,match='stop order'):summarize(sample()+[sample()[0]],{'A','B'})


def test_layup_is_retained_for_fleet_review():
    from expanded_working import summarize
    x=[dict(r,trip_type='L',revenue_service='0') for r in sample()]
    t=summarize(x,{'A','B'})['trips'][0]
    assert t['trip_type']=='L' and t['passenger_stops']==[]
    assert t['locations']==['A','JUNCTION','B']


def test_source_reuses_train_id_for_distinct_trip_types():
    from expanded_working import summarize
    revenue=sample();layup=[dict(r,trip_type='L',revenue_service='0') for r in sample()]
    assert len(summarize(revenue+layup,{'A','B'})['trips'])==2


def test_missing_train_ids_are_preserved_as_unlinked_records():
    from expanded_working import summarize
    a=sample();a[1]['train_id']=''
    result=summarize(a,{'A','B'})
    assert len(result['unlinked_rows'])==1
    assert result['unlinked_rows'][0]['gtfs_stop_id']=='JUNCTION'
    assert len(result['trips'])==1


def test_bad_source_times_are_flagged_without_rewriting_or_dropping_trip():
    from expanded_working import summarize,link_candidates
    rows=sample();rows[-1]['arrival_time']='2026-08-17T07:00:00.000'
    trips,links=link_candidates(summarize(rows,{'A','B'})['trips'])
    assert len(trips)==1 and trips[0]['last_time']=='2026-08-17T07:00:00.000'
    assert links[0]['status']=='invalid_source_times'
    assert links[0]['to_trip_index'] is None
