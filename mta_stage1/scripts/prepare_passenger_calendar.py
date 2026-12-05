"""Prepare each real study date using the approved demand and route rules.

Daily routing windows include two hours of lookahead for scope selection. They
do not authorize service after the seven-/28-day simulation's departure cutoff.
The simulator uses its separate declared study timetable and counts unfinished
passengers at cutoff. No synthetic weekday is repeated as a weekend.
"""
import argparse
from datetime import date,datetime,timedelta
import hashlib
import json
from pathlib import Path
from zoneinfo import ZoneInfo
from generate_demand import build as generate
from expanded_schedule import build as schedule
from assign_demand_routes import build as route
from select_study_demand import build as select


def checked_json(path):return json.loads(path.read_text())


def build(source,generated,output,start,days,arrivals_only=False):
    output.mkdir(parents=True,exist_ok=True);rows=[]
    for offset in range(days):
        day=start+timedelta(days=offset);name=day.isoformat();demand=generated/name
        if (demand/'manifest.json').exists():
            dm=checked_json(demand/'manifest.json')
            if dm['date']!=name:raise ValueError('Demand date mismatch')
            for part in dm['hours']:
                if hashlib.sha256((demand/part['file']).read_bytes()).hexdigest()!=part['sha256']:
                    raise ValueError('Saved arrivals changed')
                if hashlib.sha256(Path(part['source']).read_bytes()).hexdigest()!=part['source_sha256']:
                    raise ValueError('Saved hourly source changed')
        else:dm=generate(source,name,demand)
        daydir=output/name;daydir.mkdir(exist_ok=True)
        routing=daydir/'routing_schedule';assigned=daydir/'assigned';selected=daydir/'selected'
        if not arrivals_only:
            start_s=datetime.combine(day,datetime.min.time(),ZoneInfo('America/New_York')).timestamp()
            if not (routing/'inputs.json').exists():schedule(start_s,start_s+26*3600,routing)
            route(routing,demand,assigned)
            if not (selected/'manifest.json').exists():select(routing,assigned,selected)
            selection=checked_json(selected/'selection.json')
        else:selection={}
        row=dict(date=name,generated_passengers=dm['generated_passengers'],demand_directory=str(demand.resolve()),
            selection_directory=str(selected.resolve()) if selection else None,
            included_passengers=selection.get('included_passengers'),excluded_passengers=selection.get('excluded_passengers'))
        rows.append(row)
        report=dict(start=start.isoformat(),days=days,dates=rows,arrivals_complete=len(rows)==days,
            route_selection_complete=len(rows)==days and not arrivals_only,
            routing_lookahead_s=7200,simulation_ready=False,
            note='Daily preparation only; use fixed study service cutoff and common physical fleet for experiments')
        (output/'manifest.json').write_text(json.dumps(report,indent=2))
        print(json.dumps(dict(completed_date=name,dates=len(rows),days=days,**{k:row[k] for k in ('generated_passengers','included_passengers')})),flush=True)
    return report


if __name__=='__main__':
    p=argparse.ArgumentParser()
    for arg in ('source','generated','output-dir'):p.add_argument('--'+arg,type=Path,required=True)
    p.add_argument('--start',type=date.fromisoformat,default=date(2026,11,16));p.add_argument('--days',type=int,choices=[7,28],default=28)
    p.add_argument('--arrivals-only',action='store_true')
    a=p.parse_args();build(a.source,a.generated,a.output_dir,a.start,a.days,a.arrivals_only)
