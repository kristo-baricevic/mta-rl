"""Dated windows of the existing finite-fleet L timetable.

Earlier duties run under timetable control to establish the starting state.
This is continuous initialization from the source fleet's setup date, not a
claim that every window has exactly 24 hours of warm-up. No dates are repeated
or shifted to manufacture a missing timetable.
"""
from datetime import date
import json
from data_core import service_epoch
from run_physical_baseline import LBaseline, ROOT


def l_calendar_window(service_date, hours=24):
    day=date.fromisoformat(service_date)
    if hours <= 0:
        raise ValueError('Service duration must be positive')
    fleet=json.loads((ROOT/'configs/l_fleet_plan.json').read_text())
    start=service_epoch(day)
    end=start+hours*3600
    if start < fleet['scoring_start_utc_s'] or end > fleet['scoring_end_utc_s']:
        raise ValueError('Requested window is outside the saved finite-fleet timetable')
    sim=LBaseline('calibrated_service',(end-fleet['scoring_start_utc_s'])/3600)
    sim.start=start;sim.hours=hours
    sim.all_requested=[d for d in sim.all_requested if start <= d['departure_utc_s'] < end]
    sim.calendar_window=dict(service_date=service_date,service_hours=hours,finish_hours=2,
        initialization_start_utc_s=sim.engine.now,scoring_start_utc_s=start,
        scoring_end_utc_s=end,initialization='continuous_source_fleet_history')
    if not sim.all_requested:
        raise ValueError('No trips in requested timetable window')
    return sim


def calendar_catalog(fleet,duties):
    """List available full-day windows, without selecting experiment partitions.

Counts use actual departure timestamps, including after-midnight trips whose
service-date label belongs to the prior day. Coverage is not proof that trains
can physically finish their duties or that a final scenario is approved.
"""
    from datetime import datetime,timedelta
    from zoneinfo import ZoneInfo
    day=datetime.fromtimestamp(fleet['scoring_start_utc_s'],ZoneInfo('America/New_York')).date()
    rows=[]
    while service_epoch(day)+86400<=fleet['scoring_end_utc_s']:
        start=service_epoch(day);end=start+86400
        selected=[d for d in duties if start<=d['departure_utc_s']<end]
        rows.append(dict(service_date=day.isoformat(),weekday=day.strftime('%A'),
            requested_trips=len(selected),vehicles=len({d['vehicle_id'] for d in selected}),
            initialization_hours=(start-fleet['initial_setup_utc_s'])/3600,
            finish_within_saved_window=end+7200<=fleet['scoring_end_utc_s'],
            spec=dict(kind='l',service_date=day.isoformat(),hours=24,part=1,
                observation_version='plan_v1')))
        day+=timedelta(days=1)
    return rows


if __name__=='__main__':
    import argparse,hashlib
    from pathlib import Path
    import pyarrow.parquet as pq
    parser=argparse.ArgumentParser();parser.add_argument('--output-dir',type=Path,required=True)
    output=parser.parse_args().output_dir;output.mkdir(parents=True,exist_ok=False)
    fleet_path=ROOT/'configs/l_fleet_plan.json';fleet=json.loads(fleet_path.read_text())
    duties_path=ROOT/fleet['duties'];duties=pq.read_table(duties_path).to_pylist()
    rows=calendar_catalog(fleet,duties)
    report=dict(purpose='Calendar input inventory, not training or evaluation partition approval',
        days=rows,weekday_types=sorted({r['weekday'] for r in rows}),
        final_study_ready=False,
        source_sha256={str(p):hashlib.sha256(p.read_bytes()).hexdigest() for p in [fleet_path,duties_path]})
    (output/'catalog.json').write_text(json.dumps(report,indent=2))
    print(json.dumps(dict(available_days=len(rows),weekday_types=report['weekday_types'],
        complete_finish_windows=sum(r['finish_within_saved_window'] for r in rows))))
