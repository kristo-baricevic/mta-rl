"""Independently check fixed duties and simultaneous initial occupancy."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import pyarrow.parquet as pq
import shapely
from expanded_connectors import ContactGraph
from expanded_operating import load_profiles
from expanded_protection import make_protection

ROOT=Path(__file__).resolve().parents[1]


def build(fleet,output):
    plan=json.loads((fleet/'fleet_plan.json').read_text())
    trips={r['id']:r for r in pq.read_table(fleet/'requested_trips.parquet').to_pylist()}
    slots={s['id']:s for s in json.loads((fleet/'initial_position_candidates.json').read_text())}
    config=load_profiles();lengths={c:next(p['value'] for p in r['parameters'] if p['name']=='length') for c,r in config['classes'].items()}
    vehicles={v['vehicle_id']:lengths[v['vehicle_class']] for v in plan['initial_vehicles']}
    graph=ContactGraph({r['part_id']:shapely.from_wkb(r['wkb_native']) for r in pq.read_table(ROOT/'data/all_track_parts.parquet').to_pylist()})
    protection=make_protection(graph,list(slots.values()),vehicles)
    errors=[];previous={};seen=set();used=set()
    for v in plan['initial_vehicles']:
        slot=slots[v['slot_id']];vehicle=v['vehicle_id']
        if v['slot_id'] in used:errors.append(dict(kind='duplicate_initial_position',vehicle=vehicle))
        used.add(v['slot_id'])
        resources=protection.parked(slot['part_id'],slot['centre_m'],vehicle)
        if not protection.can_acquire(vehicle,resources):
            errors.append(dict(kind='initial_occupancy_conflict',vehicle=vehicle,slot=v['slot_id'],
                blockers=sorted({protection.owner[r] for r in resources if r in protection.owner})))
        else:protection.park(vehicle,slot['part_id'],slot['centre_m'])
    for a in plan['assignments']:
        trip=trips[a['trip_id']];vehicle=a['vehicle_id']
        if trip['id'] in seen:errors.append(dict(kind='duplicate_trip',trip_id=trip['id']))
        seen.add(trip['id'])
        if a['previous_trip_id']!=previous.get(vehicle):errors.append(dict(kind='broken_vehicle_chain',trip_id=trip['id']))
        if a['nominal_ready_s']>trip['departure_s']:errors.append(dict(kind='not_ready_on_schedule',trip_id=trip['id']))
        if a['previous_trip_id'] and trips[a['previous_trip_id']]['arrival_s']>trip['departure_s']:
            errors.append(dict(kind='overlapping_vehicle_trips',trip_id=trip['id']))
        previous[vehicle]=trip['id']
    if seen!=set(trips):errors.append(dict(kind='missing_requested_trips',count=len(set(trips)-seen)))
    report=dict(requested_trips=len(trips),fixed_vehicles=len(vehicles),initial_position_counts=dict(Counter(
        'terminal_first_departure' if v['slot_id'].startswith('initial-terminal:') else 'yard' for v in plan['initial_vehicles'])),
        checked_initial_occupancy=True,errors=errors,assignment_checks_pass=not errors,physical_baseline_pass=False,
        source_sha256={str(p):hashlib.sha256(p.read_bytes()).hexdigest() for p in (fleet/'fleet_plan.json',
            fleet/'requested_trips.parquet',fleet/'initial_position_candidates.json',Path(__file__))})
    output.write_text(json.dumps(report,indent=2));print(json.dumps(report,indent=2));return report


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--fleet',required=True,type=Path);p.add_argument('--output',required=True,type=Path)
    a=p.parse_args();r=build(a.fleet,a.output)
    if not r['assignment_checks_pass']:raise SystemExit(2)
