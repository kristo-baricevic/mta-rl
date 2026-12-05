"""Select a fixed passenger population from nominal scheduled journeys.

This runs before controller/disruption comparisons. It never reads simulation
outcomes. Excluded source rows are retained separately, with explicit reasons.
"""
import argparse
import hashlib
import json
import math
from collections import Counter
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq

from audit_assigned_routes import build as audit_routes
from data_core import SERVICES
from passenger_routes import RULE
from route_reachability import Reachability

SELECTION_RULE = 'nominal_selected_services_two_hour_journey_v1'
MAX_JOURNEY_S = 7200


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def save_json(path, value):
    path.write_text(json.dumps(value, indent=2, allow_nan=False) + '\n')


def build(schedule, assigned, output):
    schedule, assigned, output = map(Path, (schedule, assigned, output))
    if output.exists() and any(output.iterdir()):
        raise ValueError('Use a new selection output directory; preserve previous populations')
    settings = json.loads((schedule / 'inputs.json').read_text())
    source = json.loads((assigned / 'manifest.json').read_text())
    signature = json.loads((assigned / 'inputs.json').read_text())
    if source['rule'] != RULE or signature['rule'] != RULE:
        raise ValueError('Selection needs fixed earliest-arrival scheduled journeys')
    recorded = {Path(p).resolve(): sha for p, sha in signature['files'].items()}
    for path in (schedule / 'inputs.json', schedule / 'trips.parquet'):
        if recorded.get(path.resolve()) != digest(path):
            raise ValueError('Assigned journeys belong to a different timetable')
    trips = pq.read_table(schedule / 'trips.parquet').to_pylist()
    if any(t['service'] not in SERVICES for t in trips):
        raise ValueError('Selection must stay within the approved 19 services')
    start, end = settings['start_s'], settings['end_s']
    if not all(math.isfinite(t) for t in (start, end)) or start >= end:
        raise ValueError('Invalid timetable coverage')
    output.mkdir(parents=True, exist_ok=True)
    # Check corrupt/missing itineraries before deciding who belongs in the
    # study. A bad input is never converted into a coverage exclusion.
    audit_routes(schedule, assigned, output / 'source_audit.json')
    complexes = settings['platform_complexes']
    known = set(complexes.values())
    outgoing = {complexes[s['platform']] for t in trips for s in t['stops'][:-1]}
    incoming = {complexes[s['platform']] for t in trips for s in t['stops'][1:]}
    reachability = Reachability(trips, complexes, settings['walking_links'])
    included_total = 0
    excluded_counts, excluded_origins = Counter(), Counter()
    parts, exclusions = [], []
    source_files = [schedule / 'inputs.json', schedule / 'trips.parquet',
                    assigned / 'inputs.json', assigned / 'manifest.json']
    for index, part in enumerate(source['destinations']):
        table = pq.read_table(assigned / part['file'])
        included, excluded = [], []
        latest = reachability.latest_boarding(part['destination']) if part['unassigned_passengers'] else {}
        for row in table.to_pylist():
            if row['origin'] not in known or row['destination'] not in known:
                raise ValueError('Unknown passenger endpoint; fix mapping before selection')
            if not start <= row['arrival_s'] or row['arrival_s'] + MAX_JOURNEY_S > end:
                raise ValueError('Timetable needs two-hour lookahead for every passenger; do not exclude on truncated data')
            if row['unresolved_reason'] is not None:
                if row['arrival_s'] <= latest.get(row['origin'], -math.inf):
                    raise ValueError('Missing itinerary despite reachable service; fix routing before selection')
                reason = ('no_outgoing_selected_service' if row['origin'] not in outgoing else
                          'no_incoming_selected_service' if row['destination'] not in incoming else
                          'no_scheduled_journey_within_limit')
            elif row['scheduled_arrival_s'] - row['arrival_s'] > MAX_JOURNEY_S:
                reason = 'scheduled_journey_over_limit'
            else:
                included.append(row)
                continue
            excluded.append(dict(row, exclusion_reason=reason))
            excluded_counts[reason] += row['count']
            excluded_origins[row['origin']] += row['count']
        # Keep the existing route schema so the normal itinerary audit and
        # future experiment loader see only the preselected population.
        target = output / f'destination-{index}.parquet'
        pq.write_table(pa.Table.from_pylist(included, schema=table.schema), target, compression='zstd')
        count = sum(r['count'] for r in included)
        included_total += count
        parts.append(dict(destination=part['destination'], passengers=count, unassigned_passengers=0,
                          file=target.name, sha256=digest(target)))
        if excluded:
            target = output / f'excluded-{index}.parquet'
            schema = table.schema.append(pa.field('exclusion_reason', pa.string()))
            pq.write_table(pa.Table.from_pylist(excluded, schema=schema), target, compression='zstd')
            exclusions.append(dict(file=target.name, passengers=sum(r['count'] for r in excluded), sha256=digest(target)))
        if (index + 1) % 50 == 0:
            print(json.dumps(dict(processed_destinations=index + 1, included=included_total,
                                  excluded=sum(excluded_counts.values()))), flush=True)
    excluded_total = sum(excluded_counts.values())
    if included_total + excluded_total != source['requested_passengers']:
        raise ValueError('Selection lost passenger records')
    evidence = {str(p.resolve()): digest(p) for p in source_files}
    for name in ('select_study_demand.py', 'audit_assigned_routes.py', 'route_reachability.py'):
        path = Path(__file__).with_name(name)
        evidence[str(path.resolve())] = digest(path)
    report = dict(selection_rule=SELECTION_RULE, max_scheduled_journey_s=MAX_JOURNEY_S,
                  limit_status='Declared research assumption, not a measured MTA limit',
                  selection_basis='Nominal timetable only, before any controller/disruption run; freeze across comparisons',
                  source_passengers=source['requested_passengers'], included_passengers=included_total,
                  excluded_passengers=excluded_total, excluded_by_reason=dict(excluded_counts),
                  excluded_by_origin=dict(excluded_origins.most_common()), exclusions=exclusions,
                  ready=included_total > 0, ready_scope='Passenger selection only; not expanded simulator readiness',
                  source_sha256=evidence)
    manifest = dict(rule=RULE, selection_rule=SELECTION_RULE, complete=True, ready=included_total > 0,
                    requested_passengers=included_total, processed_passengers=included_total,
                    source_passengers=source['requested_passengers'], excluded_passengers=excluded_total,
                    unassigned_passengers=0, processed_destinations=len(parts), total_destinations=len(parts),
                    destinations=parts, selection_report='selection.json')
    save_json(output / 'selection.json', report)
    save_json(output / 'inputs.json', dict(rule=RULE, selection_rule=SELECTION_RULE,
                                         max_scheduled_journey_s=MAX_JOURNEY_S, files=evidence))
    # Publish the ready manifest last: incomplete/error builds cannot be used.
    save_json(output / 'manifest.json', manifest)
    print(json.dumps({k: report[k] for k in ('source_passengers', 'included_passengers',
                                            'excluded_passengers', 'excluded_by_reason', 'ready')}, indent=2))
    return report


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--schedule', required=True, type=Path)
    parser.add_argument('--assigned', required=True, type=Path)
    parser.add_argument('--output-dir', required=True, type=Path)
    args = parser.parse_args()
    result = build(args.schedule, args.assigned, args.output_dir)
    if not result['ready']:
        raise SystemExit(2)
