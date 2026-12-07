"""Build paired second-berth terminal arrivals under the research berth model.

At dead-end terminals where an approved direct-berth departure already links
arrival berth A (e.g. E01S) to departure berth B (e.g. E01N) on a distinct
physical platform track, an arriving train can enter berth B directly via an
explicit zero-reversal terminal crossover and then depart on its normal
prescribed outbound first leg. Outside-terminal paths remain identical.
"""
import argparse
from collections import defaultdict
import hashlib
import json
from pathlib import Path
import pyarrow.parquet as pq
import shapely

from build_fleet_paths import merged_intervals
from expanded_connectors import ContactGraph
from expanded_motion import time_movement
from expanded_movements import MovementPlanner, clear_position
from expanded_operating import load_profiles
from terminal_departure_variants import DepartureCorridor, outside_terminal

ROOT = Path(__file__).resolve().parents[1]


def arrival_variant(planner, prev_stop, arrival_point, target_berth, *,
                    train_length, margin, max_distance_m, corridor=None):
    """Find a zero-reversal arrival path from prev_stop to target_berth."""
    if arrival_point['platform_id'][:-1] != target_berth['platform_id'][:-1]:
        return None
    if arrival_point['part_id'] == target_berth['part_id']:
        return None
    if not clear_position(planner.graph, target_berth['part_id'], target_berth['centre_m'],
                          train_length, margin):
        return None
    candidates = []
    for sign in (1, -1):
        destination = dict(target_berth, direction=target_berth['direction'] * sign)
        route = planner.route(prev_stop, destination, (),
                              train_length=train_length, margin=margin,
                              max_distance_m=max_distance_m, corridor=corridor)
        if route is not None and route['reversals'] == 0:
            candidates.append(dict(
                arrival_position=destination,
                final_leg=route,
                gtfs_arrival_platform=arrival_point['platform_id'],
                physical_berth_target=target_berth['platform_id'],
                status='approved_research_terminal_berth',
            ))
    return min(candidates, key=lambda x: x['final_leg']['length_m']) if candidates else None


def build(paths, movements, departures_dir, output):
    output.mkdir(parents=True, exist_ok=False)
    config = load_profiles()
    op = {r['name']: r['value'] for r in config['operating']}
    parts = pq.read_table(ROOT / 'data/all_track_parts.parquet').to_pylist()
    graph = ContactGraph({r['part_id']: shapely.from_wkb(r['wkb_native']) for r in parts})
    switches = {r['part_id'] for r in parts if '_' in r['physical_route_id']}
    patterns = {p.stem: json.loads(p.read_text()) for p in paths.glob('p_*.json')}
    endpoints = {e['id']: e for e in json.loads((movements / 'endpoints.json').read_text())}
    permissions = json.loads((movements / 'terminal_reversal_permissions.json').read_text())
    departures = json.loads((departures_dir / 'candidates.json').read_text())

    directions = defaultdict(set)
    for p in patterns.values():
        for leg in p['chosen']['legs']:
            for s in leg['segments']:
                directions[s['part_id']].add(1 if s['to_m'] > s['from_m'] else -1)

    planners = {}
    class_params = {}
    for cls, profile in config['classes'].items():
        params = {r['name']: r['value'] for r in profile['parameters']}
        class_params[cls] = params
        spans = defaultdict(list)
        for r in permissions:
            if r['vehicle_class'] == cls:
                for part, values in r['bidirectional_intervals'].items():
                    spans[part].extend(values)
        planners[cls] = MovementPlanner(graph, direction_rules=directions,
                                        bidirectional_intervals=merged_intervals(spans))

    # Build one validated Track-2 arrival per (arrival_pattern, departure_movement_id)
    # where the departure movement already links two distinct platform tracks at the same station.
    results = []
    cache = {}
    skipped = defaultdict(int)
    for dep in departures:
        cls = dep['vehicle_class']
        fe = endpoints[dep['from_endpoint']]
        te = endpoints[dep['to_endpoint']]
        if fe['point']['part_id'] == te['point']['part_id']:
            skipped['same_track_part'] += 1
            continue
        out_pattern = patterns[dep['to_pattern']]
        out_first_seg = out_pattern['chosen']['legs'][0]['segments'][0]
        if (out_first_seg['part_id'] != te['point']['part_id']
                or abs(out_first_seg['from_m'] - te['point']['centre_m']) > 1e-5):
            skipped['outbound_start_mismatch'] += 1
            continue

        params = class_params[cls]
        for pinfo in fe['patterns']:
            if pinfo['role'] != 'arrival':
                continue
            arr_pat_id = pinfo['pattern_id']
            pat = patterns[arr_pat_id]
            pts = pat['chosen']['points']
            if len(pts) < 2:
                skipped['single_stop_pattern'] += 1
                continue
            cache_key = (cls, arr_pat_id, dep['to_endpoint'])
            if cache_key not in cache:
                prev_pt = pts[-2]
                arr_pt = pts[-1]
                leg = pat['chosen']['legs'][-1]
                stn = arr_pt['platform_id'][:-1]
                local = defaultdict(list)
                for perm in permissions:
                    if perm['vehicle_class'] == cls and perm['station'] == stn:
                        for part, values in perm['bidirectional_intervals'].items():
                            local[part].extend(values)
                local = merged_intervals(local)
                corridor = DepartureCorridor(leg['segments'], local)
                row = arrival_variant(
                    planners[cls], prev_pt, arr_pt, te['point'],
                    train_length=params['length'], margin=op['protection_margin'],
                    max_distance_m=leg['length_m'] + 2 * params['length'],
                    corridor=corridor,
                )
                if row is not None:
                    actual = [s for ph in row['final_leg']['phases'] for s in ph['segments']]
                    if outside_terminal(actual, local) != outside_terminal(leg['segments'], local):
                        raise AssertionError('Arrival variant left its prescribed mainline path')
                    last_seg = actual[-1]
                    assert last_seg['part_id'] == te['point']['part_id']
                    assert abs(last_seg['to_m'] - te['point']['centre_m']) < 1e-5
                    row['outside_terminal_path_unchanged'] = True
                    row['final_leg'] = time_movement(
                        row['final_leg'], switches, params['length'],
                        op['mainline_speed_cap'], op['switch_speed_cap'] * .44704,
                        params['acceleration'], params['braking'],
                    )
                cache[cache_key] = row
            base_row = cache[cache_key]
            if base_row is None:
                skipped['no_zero_reversal_path'] += 1
                continue
            entry = dict(
                base_row,
                id=f"arrival:{arr_pat_id}:{dep['id']}",
                arrival_pattern=arr_pat_id,
                departure_movement_id=dep['id'],
                from_endpoint=dep['from_endpoint'],
                to_endpoint=dep['to_endpoint'],
                to_pattern=dep['to_pattern'],
                service=pat['service'],
                vehicle_class=cls,
            )
            results.append(entry)

    (output / 'arrivals.json').write_text(json.dumps(results, indent=2))
    report = dict(
        candidates=len(results),
        unique_arrival_target_pairs=sum(v is not None for v in cache.values()),
        skipped=dict(skipped),
        changes_frozen_l=False,
        source_sha256={
            str(p): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in (
                movements / 'endpoints.json',
                movements / 'terminal_reversal_permissions.json',
                departures_dir / 'candidates.json',
                paths / 'coverage.json',
                Path(__file__),
            )
        },
    )
    (output / 'manifest.json').write_text(json.dumps(report, indent=2))
    print(json.dumps(report, indent=2))
    return report


if __name__ == '__main__':
    p = argparse.ArgumentParser()
    for arg in ('paths', 'movements', 'departures', 'output-dir'):
        p.add_argument('--' + arg, required=True, type=Path)
    a = p.parse_args()
    build(a.paths, a.movements, a.departures, a.output_dir)
