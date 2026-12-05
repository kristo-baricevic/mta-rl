import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))


def test_fleet_inputs_keep_every_requested_trip_and_explicit_movement_gaps():
    from expanded_fleet_inputs import prepare
    trips=[dict(id='day1',service='G',pattern_id='p',stops=[
        dict(platform='aN',arrival_s=100,departure_s=100),dict(platform='bN',arrival_s=200,departure_s=200)]),
        dict(id='day2',service='G',pattern_id='p',stops=[
        dict(platform='aN',arrival_s=86500,departure_s=86500),dict(platform='bN',arrival_s=86600,departure_s=86600)])]
    paths=[dict(pattern_id='p',variant_id='v',service='G',approved_for_simulation=False,matched_working_trips=['old-trip'])]
    history=[dict(id='old',service='G',trip_type='R',locations=['b'],tracks=[''],
                  origin='b',destination='b',first_time=None,last_time=None,
                  review_first_time='2026-08-17T10:00:00')]
    got=prepare(trips,paths,history,dict(G='short'))
    assert [t['id'] for t in got['trips']]==['day1','day2']
    assert got['trips'][0]['candidate_variant_ids']==['v']
    assert got['trips'][0]['vehicle_class']=='short'
    assert got['movements'][0]['duration_min_s'] is None
    assert got['movements'][0]['track_details_complete'] is False
    assert got['movements'][0]['approved_for_simulation'] is False
    assert got['terminals'][0]['requested_departures']==2
    assert got['ready_for_assignment'] is False
    paths[0]['matched_working_trips']=[]
    assert prepare(trips,paths,history,dict(G='short'))['trips'][0]['candidate_variant_ids']==[]


def test_operating_records_are_not_joined_across_different_track_sequences():
    from expanded_fleet_inputs import prepare
    history=[dict(id=str(i),service='G',trip_type='P',locations=['yard','a'],tracks=['Y'+str(i),'E1'],
                  origin='yard',destination='a',first_time='2026-08-17T10:00:00',
                  last_time='2026-08-17T10:10:00',review_first_time='2026-08-17T10:00:00') for i in (1,2)]
    got=prepare([],[],history,dict(G='short'))
    assert len(got['movements'])==2
    assert all(m['duration_min_s']==600 and not m['approved_for_simulation'] for m in got['movements'])


def test_inconsistent_source_dates_remain_visible_without_invented_duration():
    from expanded_fleet_inputs import prepare
    row=dict(id='overnight',service='5',trip_type='P',locations=['yard','a'],tracks=['',''],
             origin='yard',destination='a',first_time='2026-08-17T23:32:00',
             last_time='2026-08-17T00:02:00',review_first_time='2026-08-17T23:32:00')
    got=prepare([],[],[row],{'5':'long'})
    assert got['movements'][0]['duration_min_s'] is None
    assert got['movements'][0]['source_time_issues'][0]['source_trip_id']=='overnight'
