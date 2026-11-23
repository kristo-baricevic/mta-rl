import sys
from pathlib import Path
from datetime import date, datetime, timezone
import pytest
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import data_core as c

def test_after_midnight():
    assert c.parse_time('25:10:00') == 90600
    with pytest.raises(ValueError): c.parse_time('12:60:00')

def test_calendar_exceptions():
    cal = [dict(service_id='w', start_date='20261101', end_date='20270515',
                monday='1',tuesday='1',wednesday='1',thursday='1',friday='1',saturday='0',sunday='0')]
    ex = [dict(service_id='w',date='20261126',exception_type='2'),
          dict(service_id='holiday',date='20261126',exception_type='1')]
    assert c.active_services(date(2026,11,26),cal,ex) == {'holiday'}
    assert c.active_services(date(2026,11,25),cal,ex) == {'w'}

def test_dst_uses_elapsed_seconds_from_local_noon_minus_twelve_hours():
    assert c.service_epoch(date(2026,11,1)) == int(datetime(2026,11,1,5,tzinfo=timezone.utc).timestamp())
    assert c.service_epoch(date(2027,3,14)) == int(datetime(2027,3,14,4,tzinfo=timezone.utc).timestamp())
    assert c.service_epoch(date(2026,11,2)) == int(datetime(2026,11,2,5,tzinfo=timezone.utc).timestamp())

def test_trip_keys_keep_dates_distinct():
    assert c.trip_key(date(2026,11,1),'x') != c.trip_key(date(2026,11,2),'x')

def test_survey_feet_not_international_feet():
    assert c.survey_feet_to_m(1000000) == pytest.approx(304800.6096012192)

def test_multiline_parts_never_joined():
    from shapely.geometry import MultiLineString
    parts = c.geometry_parts(MultiLineString([[(0,0),(3,0)],[(100,0),(104,0)]]))
    assert len(parts) == 2
    assert sum(p.length for p in parts) == 7

def test_unreviewed_or_different_level_connection_is_rejected():
    assert not c.movement_allowed('unreviewed',0,0)
    assert not c.movement_allowed('reviewed',0,1)
    assert not c.movement_allowed('reviewed',None,None)
    assert c.movement_allowed('reviewed',0,0)

def test_missing_parameters_do_not_pass():
    assert c.validate_parameter({'status':'unresolved','value':None,'unit':'m'})
    assert c.validate_parameter({'status':'synthetic_assumption','value':1,'unit':'s'})
    assert not c.validate_parameter({'status':'synthetic_assumption','value':1,'unit':'s','low':.5,'high':2,'source':'proposal'})

def test_express_variants_remain_in_parent_service():
    assert c.service_name('FX') == 'F'
    assert c.service_name('6X') == '6'
    assert c.service_name('Q') == 'Q'

def test_invalid_stop_order_fails():
    rows=[dict(stop_sequence='1',arrival_time='12:00:00',departure_time='12:00:00'),
          dict(stop_sequence='2',arrival_time='11:59:00',departure_time='12:01:00')]
    assert c.validate_times(rows)

def test_external_track_endpoint_on_l_interior_is_not_missed():
    from shapely.geometry import LineString
    parts=[('L',LineString([(0,0),(100,0)])),('external',LineString([(50,0),(50,20)]))]
    contacts=c.endpoint_contacts(parts,{'L'},1)
    assert any(r['from_part']=='external' and r['to_part']=='L' and r['contact']=='interior' for r in contacts)
    assert all(not r['approved_for_train_movement'] for r in contacts)

def test_crossing_interiors_do_not_create_a_junction():
    from shapely.geometry import LineString
    parts=[('L',LineString([(0,0),(100,0)])),('other',LineString([(50,-20),(50,20)]))]
    assert c.endpoint_contacts(parts,{'L'},1)==[]

