import sys
from pathlib import Path
from datetime import date,timedelta
import pytest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))


@pytest.mark.parametrize('offset',range(7))
def test_real_calendar_window_keeps_fleet_and_prior_duties(offset):
    from calendar_scenarios import l_calendar_window
    day=date(2026,11,16)+timedelta(days=offset)
    sim=l_calendar_window(day.isoformat())
    assert sim.end-sim.start==86400
    assert sim.cutoff-sim.end==7200
    assert len(sim.initial)==25
    assert all(sim.start<=d['departure_utc_s']<sim.end for d in sim.all_requested)
    assert any(d['departure_utc_s']<sim.start for rows in sim.duties.values() for d in rows)
    assert {d['vehicle_id'] for d in sim.all_requested}<=set(sim.initial)
    # Calendar-specific source trips, not a Monday copy with altered timestamps.
    current=[d for d in sim.all_requested if d['service_date']==day.isoformat()]
    expected='Saturday' if offset==5 else 'Sunday' if offset==6 else 'Weekday'
    assert current and all(expected in d['source_trip_id'] for d in current)


@pytest.mark.parametrize('day,hours',[('2026-11-14',24),('2026-12-13',48),('2026-11-16',0)])
def test_missing_calendar_coverage_is_rejected(day,hours):
    from calendar_scenarios import l_calendar_window
    with pytest.raises(ValueError):l_calendar_window(day,hours)


def test_catalog_uses_physical_departure_windows_and_checks_finish_coverage():
    from calendar_scenarios import calendar_catalog
    from data_core import service_epoch
    start=service_epoch(date(2026,11,16))
    fleet=dict(scoring_start_utc_s=start,scoring_end_utc_s=start+2*86400,
        initial_setup_utc_s=start-86400,physical_vehicle_ids=['v'])
    rows=[dict(instance_id=str(i),vehicle_id='v',departure_utc_s=start+t)
          for i,t in enumerate([0,86399,86400,2*86400+1])]
    result=calendar_catalog(fleet,rows)
    assert [r['requested_trips'] for r in result]==[2,1]
    assert result[0]['service_date']=='2026-11-16'
    assert result[0]['finish_within_saved_window']
    assert not result[1]['finish_within_saved_window']
    assert result[0]['spec']['kind']=='l'
