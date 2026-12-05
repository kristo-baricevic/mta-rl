"""Bind November requests to physical-path evidence and empty-movement needs.

An August movement record is not a November train assignment. In particular,
blank track fields and absent movement end times never become zero-time moves.
"""
import argparse
import hashlib
import json
from collections import defaultdict, Counter
from datetime import datetime
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq


def prepare(trips, paths, history, service_classes):
    variants = defaultdict(list)
    for path in paths:
        if path['matched_working_trips']:
            variants[path['service'], path['pattern_id']].append(path['variant_id'])
    requested, terminals = [], {}
    seen = set()
    for trip in sorted(trips, key=lambda t: (t['stops'][0]['departure_s'], t['id'])):
        if trip['id'] in seen:
            raise ValueError('Duplicate requested trip ID')
        seen.add(trip['id'])
        if trip['service'] == 'L':
            continue  # The frozen L operating inputs stay separate.
        vehicle_class = service_classes[trip['service']]
        first, last = trip['stops'][0], trip['stops'][-1]
        requested.append(dict(id=trip['id'], service=trip['service'], pattern_id=trip['pattern_id'],
                              vehicle_class=vehicle_class, origin=first['platform'], destination=last['platform'],
                              departure_s=first['departure_s'], arrival_s=last['arrival_s'],
                              candidate_variant_ids=sorted(variants[trip['service'], trip['pattern_id']]),
                              vehicle_id=None, physical_path_assigned=False))
        for stop, field in ((first, 'requested_departures'), (last, 'requested_arrivals')):
            key = (trip['service'], stop['platform'])
            if key not in terminals:
                terminals[key] = dict(service=key[0], platform_id=key[1], station_id=key[1][:-1],
                                      requested_departures=0, requested_arrivals=0,
                                      turnback_path=None, initial_storage_slots=[], storage_paths=[])
            terminals[key][field] += 1
    grouped = defaultdict(list)
    for row in history:
        if row['service'] not in service_classes or row['trip_type'] not in ('R', 'P', 'L'):
            continue
        if len(row['locations']) != len(row['tracks']):
            raise ValueError('Movement track/location lengths differ')
        key = (row['service'], row['trip_type'], row['origin'], row['destination'],
               tuple(zip(row['locations'], row['tracks'])))
        grouped[key].append(row)
    movements = []
    for key, rows in sorted(grouped.items()):
        durations, time_issues = [], []
        for row in rows:
            if row['first_time'] and row['last_time']:
                seconds = (datetime.fromisoformat(row['last_time']) - datetime.fromisoformat(row['first_time'])).total_seconds()
                if seconds < 0:
                    time_issues.append(dict(source_trip_id=row['id'], first_time=row['first_time'],
                                            last_time=row['last_time'], reason='End precedes start in source; date rollover needs review'))
                    continue
                if seconds > 0:
                    durations.append(seconds)
        movements.append(dict(movement_evidence_id=hashlib.sha256(json.dumps(key).encode()).hexdigest()[:24],
                              service=key[0], kind={'R': 'turnback', 'P': 'put_in', 'L': 'lay_up'}[key[1]],
                              origin=key[2], destination=key[3], locations=[s for s, _ in key[4]],
                              tracks=[t for _, t in key[4]], track_details_complete=bool(key[4]) and all(t for _, t in key[4]),
                              duration_min_s=min(durations) if durations else None,
                              duration_max_s=max(durations) if durations else None,
                              source_time_issues=time_issues,
                              source_trip_ids=sorted(r['id'] for r in rows), source_records=len(rows),
                              approved_for_simulation=False))
    return dict(trips=requested, terminals=[v for _, v in sorted(terminals.items())], movements=movements,
                ready_for_assignment=False,
                remaining='Supply reviewed complete physical paths, terminal movements and finite initial parking slots before assign_fleet')


def build(schedule, paths, working, output):
    from expanded_operating import load_profiles, CONFIG
    output.mkdir(parents=True, exist_ok=False)
    files = [schedule / 'inputs.json', schedule / 'trips.parquet', paths / 'paths.parquet',
             working / 'trip_evidence.parquet', CONFIG, Path(__file__)]
    result = prepare(pq.read_table(files[1]).to_pylist(), pq.read_table(files[2]).to_pylist(),
                     pq.read_table(files[3]).to_pylist(), load_profiles()['service_classes'])
    pq.write_table(pa.Table.from_pylist(result['trips']), output / 'requested_trips.parquet', compression='zstd')
    for key in ('terminals', 'movements'):
        (output / (key + '.json')).write_text(json.dumps(result[key], indent=2))
    report = dict(requested_connecting_trips=len(result['trips']),
                  requested_trips_by_service=dict(Counter(t['service'] for t in result['trips'])),
                  requested_trips_without_historical_variant=sum(not t['candidate_variant_ids'] for t in result['trips']),
                  terminal_service_platforms=len(result['terminals']), historical_movement_templates=len(result['movements']),
                  historical_movement_records=sum(m['source_records'] for m in result['movements']),
                  movement_templates_with_track_details=sum(m['track_details_complete'] for m in result['movements']),
                  movement_templates_by_kind=dict(Counter(m['kind'] for m in result['movements'])),
                  concrete_initial_slots=0, assigned_vehicles=0, ready_for_assignment=False,
                  remaining=result['remaining'],
                  source_sha256={str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in files})
    (output / 'coverage.json').write_text(json.dumps(report, indent=2))
    print(json.dumps({k: v for k, v in report.items() if k != 'source_sha256'}, indent=2))
    return report


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    for name in ('schedule', 'paths', 'working', 'output-dir'):
        parser.add_argument('--' + name, type=Path, required=True)
    args = parser.parse_args()
    build(args.schedule, args.paths, args.working, args.output_dir)
