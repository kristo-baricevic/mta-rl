"""Fixed prescribed background trips and boundary audit for unmodeled services.

Audits all non-study GTFS services against the 19-service physical track model,
records exact inclusion/exclusion evidence per service branch and calendar
pattern, and builds pre-timed boundary-to-boundary physical paths and dated
background trip schedules for services that physically share included tracks
(B, D, and H).

Background trips carry no RL agent ID and are excluded from the primary
controlled-trip denominator, while contending on the exact same Protection
occupancy records with FIFO external boundary queues and zero teleportation.
"""
import argparse
import csv
import hashlib
import io
import json
import math
import zipfile
from collections import Counter, defaultdict, deque
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pyarrow.parquet as pq
import shapely
from pyproj import Transformer
from shapely.geometry import Point

from data_core import SERVICES, active_services, parse_time, service_epoch, service_name, trip_key
from expanded_connectors import ContactGraph
from expanded_motion import time_movement
from expanded_operating import load_profiles
from physical_core import Task

ROOT = Path(__file__).resolve().parents[1]
SURVEY_FT_TO_M = 1200.0 / 3937.0

# Background vehicle classes mapped onto the user-approved December 3
# expanded operating profiles (explicit synthetic_assumption).
BACKGROUND_CLASSES = {
    'B': 'B_10',
    'D': 'B_10',
    'H': 'B_5',
}

# Natural traffic directions for background corridor parts.
BACKGROUND_PART_DIRECTIONS = {
    'IND-C-1::part0': -1,
    'IND-C-2::part0': 1,
    'IND-A-1::part1': -1,
    'IND-A-2::part1': 1,
    'IND-A-3::part0': -1,
    'IND-A-4::part0': 1,
    'IND-B-3::part1': -1,
    'IND-B-4::part1': 1,
    'BMT-A-3::part1': 1,
    'BMT-A-4::part1': -1,
    'BMT-F-1::part0': 1,
    'BMT-F-2::part0': -1,
    'BMT-F-3::part0': 1,
    'BMT-F-4::part0': -1,
    'BMT-D-1::part1': 1,
    'BMT-D-2::part0': -1,
    'BMT-D-3::part0': 1,
    'BMT-D-4::part0': -1,
    'IND-F-3::part1': 1,
    'IND-F-4::part2': -1,
}

# Broad Channel shuttle pocket track (IND-F-6::part1, 251.9 m, unused by study trains).
H_POCKET = ('IND-F-6::part1', 125.0)

# Boundary stop sequences for each included background corridor variant.
CORRIDOR_SPECS = {
    'B_S': {
        'service': 'B',
        'direction': 'S',
        'local_4av': False,
        'stops': [
            'D13S', 'A14S', 'A15S', 'A16S', 'A17S', 'A18S', 'A19S', 'A20S',
            'A21S', 'A22S', 'A24S', 'D14S', 'D15S', 'D16S', 'D17S', 'D20S',
            'D21S', 'D22S', 'R30S', 'D24S', 'D25S', 'D26S', 'D28S',
        ],
        'shared_corridors': [
            'CPW Local IND-A-1 (A14S-A24S, shared with C/overnight A)',
            '6 Av Express IND-B-3::part1 (D14S-D22S, shared with D)',
            'Manhattan Bridge North / DeKalb / Brighton BMT-A-3::part1 (R30S-D26S, shared with Q/N)',
        ],
    },
    'B_N': {
        'service': 'B',
        'direction': 'N',
        'local_4av': False,
        'stops': [
            'D28N', 'D26N', 'D25N', 'D24N', 'R30N', 'D22N', 'D21N', 'D20N',
            'D17N', 'D16N', 'D15N', 'D14N', 'A24N', 'A22N', 'A21N', 'A20N',
            'A19N', 'A18N', 'A17N', 'A16N', 'A15N', 'A14N', 'D13N',
        ],
        'shared_corridors': [
            'Brighton / DeKalb / Manhattan Bridge North BMT-A-4::part1 (D26N-R30N, shared with Q/N)',
            '6 Av Express IND-B-4::part1 (D22N-D14N, shared with D)',
            'CPW Local IND-A-2 (A24N-A14N, shared with C/overnight A)',
        ],
    },
    'D_S_exp': {
        'service': 'D',
        'direction': 'S',
        'local_4av': False,
        'stops': [
            'D13S', 'A15S', 'A24S', 'D14S', 'D15S', 'D16S', 'D17S', 'D20S',
            'D21S', 'D22S', 'R31S', 'R36S', 'B12S',
        ],
        'shared_corridors': [
            'CPW Express IND-A-3 (A15S-A24S, shared with A)',
            '6 Av Express IND-B-3::part1 (D14S-D22S, shared with B)',
            'Manhattan Bridge North / 4 Av Express BMT-A-3 + BMT-F-3 (D22S-R36S, shared with N)',
        ],
    },
    'D_N_exp': {
        'service': 'D',
        'direction': 'N',
        'local_4av': False,
        'stops': [
            'B12N', 'R36N', 'R31N', 'D22N', 'D21N', 'D20N', 'D17N', 'D16N',
            'D15N', 'D14N', 'A24N', 'A15N', 'D13N',
        ],
        'shared_corridors': [
            '4 Av Express / DeKalb Bypass / Manhattan Bridge North BMT-F-4 + BMT-A-4 (R36N-D22N, shared with N)',
            '6 Av Express IND-B-4::part1 (D22N-D14N, shared with B)',
            'CPW Express IND-A-4 (A24N-A15N, shared with A)',
        ],
    },
    'D_S_loc': {
        'service': 'D',
        'direction': 'S',
        'local_4av': True,
        'stops': [
            'D13S', 'A15S', 'A24S', 'D14S', 'D15S', 'D16S', 'D17S', 'D20S',
            'D21S', 'D22S', 'R30S', 'R31S', 'R32S', 'R33S', 'R34S', 'R35S',
            'R36S', 'B12S',
        ],
        'shared_corridors': [
            'CPW Express IND-A-3 (A15S-A24S, shared with A)',
            '6 Av Express IND-B-3::part1 (D14S-D22S, shared with B)',
            'DeKalb / 4 Av Local BMT-A-3 + BMT-F-1 (R30S-R36S, shared with N/R)',
        ],
    },
    'D_N_loc': {
        'service': 'D',
        'direction': 'N',
        'local_4av': True,
        'stops': [
            'B12N', 'R36N', 'R35N', 'R34N', 'R33N', 'R32N', 'R31N', 'R30N',
            'D22N', 'D21N', 'D20N', 'D17N', 'D16N', 'D15N', 'D14N', 'A24N',
            'A15N', 'D13N',
        ],
        'shared_corridors': [
            '4 Av Local / DeKalb BMT-F-2 + BMT-A-4 (R36N-R30N, shared with N/R)',
            '6 Av Express IND-B-4::part1 (D22N-D14N, shared with B)',
            'CPW Express IND-A-4 (A24N-A15N, shared with A)',
        ],
    },
}


def sha256_file(path):
    h = hashlib.sha256()
    with Path(path).open('rb') as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b''):
            h.update(chunk)
    return h.hexdigest()


def read_gtfs_table(zf, name):
    with zf.open(name) as f:
        return list(csv.DictReader(io.TextIOWrapper(f, encoding='utf-8-sig')))


def part_for_stop(service, platform_id, local_4av=False):
    st, direction = platform_id[:-1], platform_id[-1]
    if service == 'H':
        return 'IND-F-3::part1' if direction == 'S' else 'IND-F-4::part2'
    if st == 'D13':
        return 'IND-C-1::part0' if direction == 'S' else 'IND-C-2::part0'
    if st.startswith('A'):
        if service == 'B':
            return 'IND-A-1::part1' if direction == 'S' else 'IND-A-2::part1'
        return 'IND-A-3::part0' if direction == 'S' else 'IND-A-4::part0'
    if st in ('D14', 'D15', 'D16', 'D17', 'D20', 'D21', 'D22'):
        return 'IND-B-3::part1' if direction == 'S' else 'IND-B-4::part1'
    if st in ('R30', 'D24', 'D25', 'D26', 'D28'):
        return 'BMT-A-3::part1' if direction == 'S' else 'BMT-A-4::part1'
    if st in ('R31', 'R32', 'R33', 'R34', 'R35', 'R36'):
        if local_4av:
            return 'BMT-F-1::part0' if direction == 'S' else 'BMT-F-2::part0'
        return 'BMT-F-3::part0' if direction == 'S' else 'BMT-F-4::part0'
    if st == 'B12':
        return 'BMT-D-1::part1' if direction == 'S' else 'BMT-D-2::part0'
    raise ValueError(f'Unmapped background stop: {service} {platform_id}')


def load_approved_centres(paths_dir):
    centres = {}
    modeled_parts = defaultdict(set)
    modeled_stops = set()
    modeled_spans = defaultdict(lambda: [math.inf, -math.inf])
    for p in sorted(Path(paths_dir).glob('p_*.json')):
        d = json.loads(p.read_text())
        svc = d['service']
        for pt in d['chosen']['points']:
            centres[(pt['platform_id'], pt['part_id'])] = pt['centre_m']
            modeled_stops.add(pt['platform_id'])
        for leg in d['chosen']['legs']:
            for seg in leg['segments']:
                pid = seg['part_id']
                modeled_parts[pid].add(svc)
                lo, hi = sorted((seg['from_m'], seg['to_m']))
                modeled_spans[pid][0] = min(modeled_spans[pid][0], lo)
                modeled_spans[pid][1] = max(modeled_spans[pid][1], hi)
    for r in pq.read_table(ROOT / 'data/l_research_service_paths.parquet').to_pylist():
        if 'part_id' in r:
            modeled_parts[r['part_id']].add('L')
    return centres, modeled_parts, modeled_stops, modeled_spans


def stop_position(platform_id, part_id, approved_centres, stops_by_id, geoms, transformer):
    if (platform_id, part_id) in approved_centres:
        return approved_centres[(platform_id, part_id)]
    s = stops_by_id[platform_id[:-1]]
    pt = Point(*transformer.transform(float(s['stop_lon']), float(s['stop_lat'])))
    return round(geoms[part_id].project(pt) * SURVEY_FT_TO_M, 6)


def _route_leg(graph, a_part, a_m, b_part, b_m, direction_rules, forbidden_parts=()):
    rules = dict(direction_rules)
    for fp in forbidden_parts:
        rules[fp] = set()
    routed = graph.route(a_part, a_m, b_part, b_m, direction_rules=rules)
    if routed is None:
        raise ValueError(f'No directed GIS path from ({a_part}, {a_m}) to ({b_part}, {b_m})')
    return routed['segments']


def _time_segments(segments, switches, params, op):
    timed = time_movement(
        {'phases': [{'segments': segments}]},
        switches,
        params['length'],
        op['mainline_speed_cap'],
        op['switch_speed_cap'] * 0.44704,
        params['acceleration'],
        params['braking'],
    )
    return timed['phases'][0]


def build_background_patterns(graph, geoms, stops_by_id, approved_centres, switches, config):
    op = {r['name']: r['value'] for r in config['operating']}
    classes = {c: {p['name']: p['value'] for p in r['parameters']} for c, r in config['classes'].items()}
    transformer = Transformer.from_crs('EPSG:4326', 'EPSG:2263', always_xy=True)
    dir_rules = {pid: {sign} for pid, sign in BACKGROUND_PART_DIRECTIONS.items()}

    patterns = {}
    for name, spec in CORRIDOR_SPECS.items():
        svc = spec['service']
        cls = BACKGROUND_CLASSES[svc]
        params = classes[cls]
        local_4av = spec['local_4av']
        points = []
        for plat in spec['stops']:
            pid = part_for_stop(svc, plat, local_4av=local_4av)
            cm = stop_position(plat, pid, approved_centres, stops_by_id, geoms, transformer)
            points.append({'platform_id': plat, 'part_id': pid, 'centre_m': cm})
        legs = []
        for a, b in zip(points, points[1:]):
            forbidden = ()
            # Enforce real express bypasses instead of cutting through local tracks.
            if svc == 'D' and not local_4av:
                if a['platform_id'] == 'D13S' and b['platform_id'] == 'A15S':
                    forbidden = ('IND-A-1::part1', 'IND-A-5::part6')
                elif a['platform_id'] == 'R31N' and b['platform_id'] == 'D22N':
                    forbidden = ('BMT-F-2::part0',)
            elif svc == 'D' and local_4av:
                if a['platform_id'] == 'D13S' and b['platform_id'] == 'A15S':
                    forbidden = ('IND-A-1::part1', 'IND-A-5::part6')
            segs = _route_leg(graph, a['part_id'], a['centre_m'], b['part_id'], b['centre_m'], dir_rules, forbidden)
            legs.append(_time_segments(segs, switches, params, op))
        patterns[name] = {
            'variant': name,
            'service': svc,
            'direction': spec['direction'],
            'vehicle_class': cls,
            'entry_boundary': {'part_id': points[0]['part_id'], 'centre_m': points[0]['centre_m'], 'stop_id': points[0]['platform_id']},
            'exit_boundary': {'part_id': points[-1]['part_id'], 'centre_m': points[-1]['centre_m'], 'stop_id': points[-1]['platform_id']},
            'points': points,
            'legs': legs,
            'shared_corridors': spec['shared_corridors'],
        }

    # Build H (Rockaway Park Shuttle) pocket-to-pocket round-trip pattern.
    h_cls = BACKGROUND_CLASSES['H']
    h_params = classes[h_cls]
    h_out_stops = ['H04S', 'H12S', 'H13S', 'H14S', 'H15S']
    h_ret_stops = ['H15N', 'H14N', 'H13N', 'H12N', 'H04N']
    h_out_pts = [
        {'platform_id': s, 'part_id': 'IND-F-3::part1',
         'centre_m': stop_position(s, 'IND-F-3::part1', approved_centres, stops_by_id, geoms, transformer)}
        for s in h_out_stops
    ]
    h_ret_pts = [
        {'platform_id': s, 'part_id': 'IND-F-4::part2',
         'centre_m': stop_position(s, 'IND-F-4::part2', approved_centres, stops_by_id, geoms, transformer)}
        for s in h_ret_stops
    ]

    # Pull-out from Broad Channel pocket IND-F-6::part1 -> H04S via crossover 305A/305B.
    pull_out_segs = graph.route(H_POCKET[0], H_POCKET[1], h_out_pts[0]['part_id'], h_out_pts[0]['centre_m'])['segments']
    pull_in_segs = graph.route(h_ret_pts[-1]['part_id'], h_ret_pts[-1]['centre_m'], H_POCKET[0], H_POCKET[1])['segments']
    out_legs = [
        _time_segments(_route_leg(graph, a['part_id'], a['centre_m'], b['part_id'], b['centre_m'], dir_rules), switches, h_params, op)
        for a, b in zip(h_out_pts, h_out_pts[1:])
    ]
    ret_legs = [
        _time_segments(_route_leg(graph, a['part_id'], a['centre_m'], b['part_id'], b['centre_m'], dir_rules), switches, h_params, op)
        for a, b in zip(h_ret_pts, h_ret_pts[1:])
    ]
    # Two-berth Rockaway Park turnaround options (Track 1 direct crossover departure + Track 2 arrival fallback).
    h14s, h15s = h_out_pts[-2], h_out_pts[-1]
    h15n, h14n = h_ret_pts[0], h_ret_pts[1]
    alt_arrival_segs = graph.route(h14s['part_id'], h14s['centre_m'], h15n['part_id'], h15n['centre_m'])['segments']
    direct_dep_segs = graph.route(h15s['part_id'], h15s['centre_m'], h14n['part_id'], h14n['centre_m'])['segments']

    patterns['H_roundtrip'] = {
        'variant': 'H_roundtrip',
        'service': 'H',
        'direction': 'roundtrip',
        'vehicle_class': h_cls,
        'entry_boundary': {'part_id': H_POCKET[0], 'centre_m': H_POCKET[1], 'stop_id': 'H04_POCKET'},
        'exit_boundary': {'part_id': H_POCKET[0], 'centre_m': H_POCKET[1], 'stop_id': 'H04_POCKET'},
        'pull_out': _time_segments(pull_out_segs, switches, h_params, op),
        'pull_in': _time_segments(pull_in_segs, switches, h_params, op),
        'outbound_points': h_out_pts,
        'outbound_legs': out_legs,
        'outbound_alt_final_leg': _time_segments(alt_arrival_segs, switches, h_params, op),
        'return_points': h_ret_pts,
        'return_legs': ret_legs,
        'return_direct_first_leg': _time_segments(direct_dep_segs, switches, h_params, op),
        'shared_corridors': [
            'Rockaway Park Branch IND-F-3::part1 / IND-F-4::part2 (H04-H15, shared with A)',
        ],
    }
    return patterns


def classify_gtfs_trip(route_id, stop_rows):
    """Map a non-study GTFS trip to a modeled corridor variant and boundary slice."""
    stop_ids = [r['stop_id'] for r in stop_rows]
    idx = {s: i for i, s in enumerate(stop_ids)}
    if route_id == 'B':
        if 'D13S' in idx and 'D28S' in idx and idx['D13S'] < idx['D28S']:
            variant = 'B_S'
        elif 'D28N' in idx and 'D13N' in idx and idx['D28N'] < idx['D13N']:
            variant = 'B_N'
        else:
            return None
        spec = CORRIDOR_SPECS[variant]['stops']
        sliced = [stop_rows[idx[s]] for s in spec]
        return variant, sliced

    if route_id == 'D':
        # Determine direction & local vs express along 4 Av.
        if 'D13S' in idx and 'B12S' in idx and idx['D13S'] < idx['B12S']:
            variant = 'D_S_loc' if 'R30S' in idx else 'D_S_exp'
        elif 'B12N' in idx and 'D13N' in idx and idx['B12N'] < idx['D13N']:
            variant = 'D_N_loc' if 'R30N' in idx else 'D_N_exp'
        else:
            return None
        spec = CORRIDOR_SPECS[variant]['stops']
        sliced = [stop_rows[idx[s]] for s in spec]
        return variant, sliced

    if route_id == 'H':
        if stop_ids == ['H04S', 'H12S', 'H13S', 'H14S', 'H15S']:
            return 'H_S', stop_rows
        if stop_ids == ['H15N', 'H14N', 'H13N', 'H12N', 'H04N']:
            return 'H_N', stop_rows
        return None
    return None


def build_boundary_report(zf, modeled_stops, modeled_parts, modeled_spans, geoms, stops_by_id, patterns):
    """Audit every non-study GTFS service, branch, and calendar pattern."""
    routes = read_gtfs_table(zf, 'routes.txt')
    trips = read_gtfs_table(zf, 'trips.txt')
    stop_times = read_gtfs_table(zf, 'stop_times.txt')

    bg_routes = sorted({r['route_id'] for r in routes if service_name(r['route_id']) not in SERVICES})
    bg_trips = {t['trip_id']: t for t in trips if service_name(t['route_id']) not in SERVICES}
    st_by_trip = defaultdict(list)
    for r in stop_times:
        if r['trip_id'] in bg_trips:
            st_by_trip[r['trip_id']].append(r)
    for rows in st_by_trip.values():
        rows.sort(key=lambda r: int(r['stop_sequence']))

    # Compute exact FS Prospect Park clearance vs Q on BMT-A-2::part1.
    transformer = Transformer.from_crs('EPSG:4326', 'EPSG:2263', always_xy=True)
    d26_pt = Point(*transformer.transform(float(stops_by_id['D26']['stop_lon']), float(stops_by_id['D26']['stop_lat'])))
    fs_d26_m = round(geoms['BMT-A-2::part1'].project(d26_pt) * SURVEY_FT_TO_M, 2)
    q_a2_min_m = round(modeled_spans['BMT-A-2::part1'][0], 2)

    excluded_reasons = {
        '7': 'Flushing Line (IRT-C) has 0 shared stations, 0 shared physical track parts, and 0 endpoint contacts with the 19 study services.',
        '7X': 'Flushing Express (IRT-C) has 0 shared stations, 0 shared physical track parts, and 0 endpoint contacts with the 19 study services.',
        'GS': '42 St Shuttle (IRT-MM-1S/3S/4S) has 0 shared stations and 0 revenue-track overlaps with the 19 study services.',
        'FS': (
            f'Franklin Av Shuttle (BMT-O-2 -> BMT-A-2::part1) stops at D26 Prospect Park at {fs_d26_m} m, '
            f'whereas Q only enters BMT-A-2::part1 at {q_a2_min_m} m ({round(q_a2_min_m - fs_d26_m, 1)} m south); '
            'zero shared track cell or switch overlap.'
        ),
        'SI': 'Staten Island Railway has 0 shared stations and is physically disconnected from NYC subway GIS tracks.',
    }

    services_report = {}
    for rid in bg_routes:
        by_cal = Counter()
        branch_counts = defaultdict(lambda: Counter())
        overlap_stops = set()
        mapped_variants = Counter()
        unmapped = 0
        for tid, t in bg_trips.items():
            if t['route_id'] != rid:
                continue
            rows = st_by_trip[tid]
            seq = tuple(r['stop_id'] for r in rows)
            by_cal[t['service_id']] += 1
            branch_key = f"{t['direction_id']}:{seq[0]}->{seq[-1]}:{len(seq)}stops"
            branch_counts[branch_key][t['service_id']] += 1
            overlap_stops.update(s for s in seq if s in modeled_stops)
            if rid in BACKGROUND_CLASSES:
                classified = classify_gtfs_trip(rid, rows)
                if classified is None:
                    unmapped += 1
                else:
                    mapped_variants[classified[0]] += 1
        included = rid in BACKGROUND_CLASSES
        entry = {
            'service': rid,
            'included': included,
            'calendar_trip_counts': dict(sorted(by_cal.items())),
            'total_template_trips': sum(by_cal.values()),
            'overlapping_modeled_stops': len(overlap_stops),
            'branches': {k: dict(sorted(v.items())) for k, v in sorted(branch_counts.items())},
        }
        if included:
            entry['vehicle_class'] = BACKGROUND_CLASSES[rid]
            entry['vehicle_class_status'] = 'synthetic_assumption'
            entry['mapped_corridor_variants'] = dict(sorted(mapped_variants.items()))
            entry['unmapped_template_trips'] = unmapped
            variant_keys = [k for k in patterns if patterns[k]['service'] == rid]
            entry['boundaries'] = {
                k: {
                    'entry': patterns[k]['entry_boundary'],
                    'exit': patterns[k]['exit_boundary'],
                    'shared_corridors': patterns[k]['shared_corridors'],
                }
                for k in variant_keys
            }
            if unmapped:
                raise ValueError(f'Unmapped background trips for {rid}: {unmapped}')
        else:
            entry['exclusion_reason'] = excluded_reasons[rid]
        services_report[rid] = entry

    return {
        'study_services_count': len(SERVICES),
        'non_study_services_audited': bg_routes,
        'included_background_services': sorted(BACKGROUND_CLASSES),
        'excluded_non_study_services': sorted(set(bg_routes) - set(BACKGROUND_CLASSES)),
        'recursive_transfer_expansion': False,
        'services': services_report,
    }


def build_dated_trips(zf, patterns, start_s, end_s, minimum_stop_s=10.0):
    """Expand fixed dated background trips overlapping [start_s, end_s)."""
    calendar = read_gtfs_table(zf, 'calendar.txt')
    exceptions = read_gtfs_table(zf, 'calendar_dates.txt')
    trips = [t for t in read_gtfs_table(zf, 'trips.txt') if t['route_id'] in BACKGROUND_CLASSES]
    by_tid = {t['trip_id']: t for t in trips}
    st_by_tid = defaultdict(list)
    for r in read_gtfs_table(zf, 'stop_times.txt'):
        if r['trip_id'] in by_tid:
            st_by_tid[r['trip_id']].append(r)
    for rows in st_by_tid.values():
        rows.sort(key=lambda r: int(r['stop_sequence']))

    tz = ZoneInfo('America/New_York')
    first_day = datetime.fromtimestamp(start_s, tz).date() - timedelta(days=2)
    last_day = datetime.fromtimestamp(end_s, tz).date() + timedelta(days=1)

    bd_trips = []
    h_south = []
    h_north = []

    day = first_day
    while day <= last_day:
        epoch = service_epoch(day)
        active = active_services(day, calendar, exceptions)
        for t in trips:
            if t['service_id'] not in active:
                continue
            rows = st_by_tid[t['trip_id']]
            classified = classify_gtfs_trip(t['route_id'], rows)
            if classified is None:
                continue
            variant, sliced = classified
            stops = [
                {
                    'platform': r['stop_id'],
                    'arrival_s': epoch + parse_time(r['arrival_time']),
                    'departure_s': epoch + parse_time(r['departure_time']),
                }
                for r in sliced
            ]
            t_start = stops[0]['departure_s']
            t_end = stops[-1]['arrival_s']
            tk = trip_key(day, t['trip_id'])
            if t['route_id'] in ('B', 'D'):
                # Include trips that enter within [start_s, end_s) (no new trips after service_end_s).
                if t_start < start_s or t_start >= end_s:
                    continue
                pat = patterns[variant]
                bd_trips.append({
                    'background_trip_id': f'bg:{tk}',
                    'source_trip_ids': [tk],
                    'service': t['route_id'],
                    'service_date': day.isoformat(),
                    'variant': variant,
                    'vehicle_class': pat['vehicle_class'],
                    'entry_boundary': pat['entry_boundary'],
                    'exit_boundary': pat['exit_boundary'],
                    'scheduled_entry_s': t_start,
                    'scheduled_exit_s': t_end,
                    'stops': stops,
                })
            else:
                # Collect H trips in a slightly padded window for exact southbound->northbound pairing.
                if t_end < start_s - 3600 or t_start > end_s + 3600:
                    continue
                rec = {
                    'trip_id': tk,
                    'service_date': day.isoformat(),
                    'start_s': t_start,
                    'end_s': t_end,
                    'stops': stops,
                }
                if variant == 'H_S':
                    h_south.append(rec)
                else:
                    h_north.append(rec)
        day += timedelta(days=1)

    # Pair each H southbound trip (H04S->H15S) FIFO with its return H northbound trip (H15N->H04N).
    h_south.sort(key=lambda r: (r['start_s'], r['trip_id']))
    h_north.sort(key=lambda r: (r['start_s'], r['trip_id']))
    h_pat = patterns['H_roundtrip']
    pull_out_s = h_pat['pull_out']['motion_seconds']
    pull_in_s = h_pat['pull_in']['motion_seconds']
    used_north = set()
    h_trips = []
    for out_rec in h_south:
        entry_s = out_rec['start_s'] - pull_out_s - minimum_stop_s
        if entry_s < start_s or out_rec['start_s'] >= end_s:
            continue
        # Match earliest unused northbound trip departing H15N at least 60 s after scheduled H15S arrival.
        match_idx = None
        for idx, ret_rec in enumerate(h_north):
            if idx in used_north:
                continue
            if ret_rec['start_s'] >= out_rec['end_s'] + 60.0:
                match_idx = idx
                break
        if match_idx is None:
            # Synthesize immediate return turnaround if at the extreme tail of the GTFS window.
            turn_dep = out_rec['end_s'] + 120.0
            ret_stops = [
                {'platform': 'H15N', 'arrival_s': turn_dep, 'departure_s': turn_dep},
                {'platform': 'H14N', 'arrival_s': turn_dep + 120.0, 'departure_s': turn_dep + 120.0},
                {'platform': 'H13N', 'arrival_s': turn_dep + 210.0, 'departure_s': turn_dep + 210.0},
                {'platform': 'H12N', 'arrival_s': turn_dep + 300.0, 'departure_s': turn_dep + 300.0},
                {'platform': 'H04N', 'arrival_s': turn_dep + 540.0, 'departure_s': turn_dep + 540.0},
            ]
            src_ids = [out_rec['trip_id']]
            exit_s = ret_stops[-1]['arrival_s'] + minimum_stop_s + pull_in_s
        else:
            used_north.add(match_idx)
            ret_rec = h_north[match_idx]
            ret_stops = ret_rec['stops']
            src_ids = [out_rec['trip_id'], ret_rec['trip_id']]
            exit_s = ret_rec['end_s'] + minimum_stop_s + pull_in_s
        h_trips.append({
            'background_trip_id': f"bg:{out_rec['trip_id']}",
            'source_trip_ids': src_ids,
            'service': 'H',
            'service_date': out_rec['service_date'],
            'variant': 'H_roundtrip',
            'vehicle_class': h_pat['vehicle_class'],
            'entry_boundary': h_pat['entry_boundary'],
            'exit_boundary': h_pat['exit_boundary'],
            'scheduled_entry_s': entry_s,
            'scheduled_exit_s': exit_s,
            'outbound_stops': out_rec['stops'],
            'return_stops': ret_stops,
        })

    all_trips = sorted(bd_trips + h_trips, key=lambda r: (r['scheduled_entry_s'], r['background_trip_id']))
    for i, rec in enumerate(all_trips, 1):
        rec['vehicle_id'] = f'BG{i:05d}'
    return all_trips


class BackgroundBoundaryManager:
    """FIFO external boundary admission and lifecycle accounting for background trips."""

    def __init__(self, engine, patterns, trips, *, minimum_stop_s=10.0, terminal_prep_s=120.0):
        self.engine = engine
        self.patterns = patterns
        self.trips = list(trips)
        self.minimum_stop_s = float(minimum_stop_s)
        self.terminal_prep_s = float(terminal_prep_s)
        self.queues = defaultdict(deque)
        self.records = {}
        self.max_queue_depth = defaultdict(int)
        self.boundary_cooldown_until = {}
        for trip in sorted(self.trips, key=lambda r: (r['scheduled_entry_s'], r['background_trip_id'])):
            entry = trip['entry_boundary']
            bkey = (entry['part_id'], round(float(entry['centre_m']), 6))
            self.queues[bkey].append(trip)
            self.records[trip['background_trip_id']] = {
                'background_trip_id': trip['background_trip_id'],
                'vehicle_id': trip['vehicle_id'],
                'service': trip['service'],
                'variant': trip['variant'],
                'source_trip_ids': list(trip.get('source_trip_ids', [trip['background_trip_id']])),
                'entry_boundary': dict(entry),
                'exit_boundary': dict(trip['exit_boundary']),
                'scheduled_entry_s': float(trip['scheduled_entry_s']),
                'scheduled_exit_s': float(trip['scheduled_exit_s']),
                'admitted_s': None,
                'completed_s': None,
                'boundary_wait_s': None,
                'exit_delay_s': None,
                'queued_at_boundary': False,
            }

    def next_time(self, until):
        nxt = until
        now = self.engine.now
        for bkey, q in self.queues.items():
            if not q:
                continue
            ready_at = max(q[0]['scheduled_entry_s'], self.boundary_cooldown_until.get(bkey, -math.inf))
            if ready_at > now + 1e-8:
                nxt = min(nxt, ready_at)
        return nxt

    def _first_segments(self, trip):
        pat = self.patterns[trip['variant']]
        if trip['variant'] == 'H_roundtrip':
            return pat['pull_out']['segments']
        return pat['legs'][0]['segments']

    def _can_admit(self, trip):
        e = self.engine
        vid = trip['vehicle_id']
        entry = trip['entry_boundary']
        first_segs = self._first_segments(trip)
        if e.coordinator is not None and hasattr(e.coordinator, 'boundary_clear'):
            return e.coordinator.boundary_clear(vid, entry['part_id'], entry['centre_m'], first_segs)
        needed = e.p.parked(entry['part_id'], entry['centre_m'], vehicle=vid)
        return e.p.can_acquire(vid, needed)

    def try_admit(self):
        e = self.engine
        now = e.now
        admitted = 0
        for bkey in sorted(self.queues):
            q = self.queues[bkey]
            while q and q[0]['scheduled_entry_s'] <= now + 1e-8:
                due = 0
                for item in q:
                    if item['scheduled_entry_s'] <= now + 1e-8:
                        due += 1
                    else:
                        break
                if due > self.max_queue_depth[bkey]:
                    self.max_queue_depth[bkey] = due
                trip = q[0]
                rec = self.records[trip['background_trip_id']]
                if now + 1e-8 < self.boundary_cooldown_until.get(bkey, -math.inf):
                    rec['queued_at_boundary'] = True
                    break
                if not self._can_admit(trip):
                    rec['queued_at_boundary'] = True
                    break
                entry = trip['entry_boundary']
                ok = e.enter_background(trip['vehicle_id'], self.program(trip), entry['part_id'], entry['centre_m'])
                assert ok, f"Failed to admit clear background trip {trip['background_trip_id']}"
                q.popleft()
                rec['admitted_s'] = now
                rec['boundary_wait_s'] = max(0.0, now - rec['scheduled_entry_s'])
                admitted += 1
        return admitted

    def program(self, trip):
        e = self.engine
        tid = trip['background_trip_id']
        rec = self.records[tid]
        pat = self.patterns[trip['variant']]
        if trip['variant'] == 'H_roundtrip':
            yield Task(f'bg_move:{tid}:pull_out', [[pat['pull_out']]], e.now, pace_to_target=False)
            ready = e.now + self.minimum_stop_s
            out_stops = trip['outbound_stops']
            out_legs = pat['outbound_legs']
            on_north_berth = False
            for i, phase in enumerate(out_legs):
                dep = max(ready, out_stops[i]['departure_s'])
                target = out_stops[i + 1]['arrival_s'] - (self.minimum_stop_s if i < len(out_legs) - 1 else 0.0)
                alts = [[phase], [pat['outbound_alt_final_leg']]] if i == len(out_legs) - 1 else [[phase]]
                res = yield Task(f'background:{tid}:out:{i}', alts, dep, target)
                if len(alts) > 1 and res.get('choice', 0) == 1:
                    on_north_berth = True
                ready = e.now + self.minimum_stop_s
            ret_stops = trip['return_stops']
            ret_legs = pat['return_legs']
            ready = max(e.now + self.terminal_prep_s, ret_stops[0]['departure_s'])
            for i, phase in enumerate(ret_legs):
                use_direct = (i == 0 and not on_north_berth)
                chosen = pat['return_direct_first_leg'] if use_direct else phase
                dep = max(ready, ret_stops[i]['departure_s'])
                target = ret_stops[i + 1]['arrival_s'] - (self.minimum_stop_s if i < len(ret_legs) - 1 else 0.0)
                label = f'bg_move:{tid}:ret:0' if use_direct else f'background:{tid}:ret:{i}'
                yield Task(label, [[chosen]], dep, target)
                ready = e.now + self.minimum_stop_s
            yield Task(f'bg_move:{tid}:pull_in', [[pat['pull_in']]], ready, pace_to_target=False)
        else:
            stops = trip['stops']
            legs = pat['legs']
            ready = e.now
            for i, phase in enumerate(legs):
                dep = max(ready, stops[i]['departure_s'])
                target = stops[i + 1]['arrival_s'] - (self.minimum_stop_s if i < len(legs) - 1 else 0.0)
                yield Task(f'background:{tid}:{i}', [[phase]], dep, target)
                ready = e.now + self.minimum_stop_s
        rec['completed_s'] = e.now
        rec['exit_delay_s'] = e.now - rec['scheduled_exit_s']
        exit_b = trip['exit_boundary']
        exit_bkey = (exit_b['part_id'], round(float(exit_b['centre_m']), 6))
        self.boundary_cooldown_until[exit_bkey] = max(self.boundary_cooldown_until.get(exit_bkey, -math.inf), e.now + 1.0)

    def report(self):
        now = self.engine.now
        due_entry = [r for r in self.records.values() if r['scheduled_entry_s'] <= now + 1e-8]
        admitted = [r for r in due_entry if r['admitted_s'] is not None]
        completed = [r for r in admitted if r['completed_s'] is not None]
        queued_now = [r for r in due_entry if r['admitted_s'] is None]
        ever_queued = [r for r in due_entry if r['queued_at_boundary']]
        waits = [r['boundary_wait_s'] for r in admitted] + [max(0.0, now - r['scheduled_entry_s']) for r in queued_now]
        delays = [r['exit_delay_s'] for r in completed]
        by_service = {}
        for svc in sorted({r['service'] for r in self.records.values()}):
            s_due = [r for r in due_entry if r['service'] == svc]
            s_adm = [r for r in s_due if r['admitted_s'] is not None]
            s_cmp = [r for r in s_adm if r['completed_s'] is not None]
            s_q = [r for r in s_due if r['admitted_s'] is None]
            s_waits = [r['boundary_wait_s'] for r in s_adm] + [max(0.0, now - r['scheduled_entry_s']) for r in s_q]
            by_service[svc] = {
                'scheduled_entry_by_cutoff': len(s_due),
                'source_trips_scheduled_by_cutoff': sum(len(r['source_trip_ids']) for r in s_due),
                'admitted': len(s_adm),
                'completed': len(s_cmp),
                'active': len(s_adm) - len(s_cmp),
                'queued_at_cutoff': len(s_q),
                'ever_queued_at_boundary': sum(1 for r in s_due if r['queued_at_boundary']),
                'max_boundary_wait_s': max(s_waits, default=0.0),
                'max_exit_delay_s': max((r['exit_delay_s'] for r in s_cmp), default=None),
            }
        return {
            'included_services': sorted({r['service'] for r in self.records.values()}),
            'total_catalog_runs': len(self.records),
            'scheduled_entry_by_cutoff': len(due_entry),
            'admitted': len(admitted),
            'completed': len(completed),
            'active': len(admitted) - len(completed),
            'queued_at_cutoff': len(queued_now),
            'ever_queued_at_boundary': len(ever_queued),
            'max_boundary_wait_s': max(waits, default=0.0),
            'mean_boundary_wait_s': (sum(waits) / len(waits)) if waits else 0.0,
            'max_exit_delay_s': max(delays, default=None),
            'max_queue_depth_by_boundary': {f'{p}@{x}': d for (p, x), d in sorted(self.max_queue_depth.items())},
            'by_service': by_service,
        }


def build_catalog(gtfs_zip, paths_dir, timings_dir, output_dir, *, start_s, end_s):
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=False)
    config = load_profiles()
    op = {r['name']: r['value'] for r in config['operating']}
    switches = set(json.loads((Path(timings_dir) / 'manifest.json').read_text())['switch_parts'])

    parts_rows = pq.read_table(ROOT / 'data/all_track_parts.parquet').to_pylist()
    geoms = {r['part_id']: shapely.from_wkb(r['wkb_native']) for r in parts_rows}
    stops_by_id = {r['stop_id']: r for r in pq.read_table(ROOT / 'data/stops.parquet').to_pylist()}
    graph = ContactGraph(geoms)

    approved_centres, modeled_parts, modeled_stops, modeled_spans = load_approved_centres(paths_dir)
    patterns = build_background_patterns(graph, geoms, stops_by_id, approved_centres, switches, config)

    with zipfile.ZipFile(gtfs_zip) as zf:
        boundary_report = build_boundary_report(zf, modeled_stops, modeled_parts, modeled_spans, geoms, stops_by_id, patterns)
        dated_trips = build_dated_trips(zf, patterns, start_s, end_s, minimum_stop_s=op['minimum_station_stop'])

    (output_dir / 'boundary_report.json').write_text(json.dumps(boundary_report, indent=2) + '\n')
    (output_dir / 'patterns.json').write_text(json.dumps(patterns, indent=2) + '\n')
    (output_dir / 'trips.json').write_text(json.dumps(dated_trips, indent=2) + '\n')

    manifest = {
        'window': {'start_s': start_s, 'end_s': end_s},
        'included_services': sorted(BACKGROUND_CLASSES),
        'excluded_services': boundary_report['excluded_non_study_services'],
        'pattern_variants': sorted(patterns),
        'dated_background_runs': len(dated_trips),
        'dated_runs_by_service': dict(sorted(Counter(r['service'] for r in dated_trips).items())),
        'dated_source_trips_by_service': dict(sorted(Counter(r['service'] for r in dated_trips for _ in r['source_trip_ids']).items())),
        'source_sha256': {
            str(gtfs_zip): sha256_file(gtfs_zip),
            str(ROOT / 'data/all_track_parts.parquet'): sha256_file(ROOT / 'data/all_track_parts.parquet'),
            str(ROOT / 'data/stops.parquet'): sha256_file(ROOT / 'data/stops.parquet'),
            str(ROOT / 'configs/expanded_operating_assumptions.json'): sha256_file(ROOT / 'configs/expanded_operating_assumptions.json'),
            str(Path(timings_dir) / 'manifest.json'): sha256_file(Path(timings_dir) / 'manifest.json'),
        },
        'note': (
            'Fixed prescribed background trips at modeled boundaries for unmodeled services '
            'sharing physical tracks with the 19 study services. Excluded from RL agent IDs '
            'and the primary controlled-trip denominator.'
        ),
    }
    (output_dir / 'manifest.json').write_text(json.dumps(manifest, indent=2) + '\n')
    return manifest


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--gtfs', type=Path, default=Path('/Users/kristo/Repos/MTA_RL/research_evidence/regular_gtfs.zip'))
    p.add_argument('--paths', type=Path, required=True)
    p.add_argument('--timings', type=Path, required=True)
    p.add_argument('--output', type=Path, required=True)
    p.add_argument('--fleet', type=Path, help='Optional fleet dir to read setup_s..service_end_s window')
    p.add_argument('--start-s', type=float)
    p.add_argument('--end-s', type=float)
    args = p.parse_args()
    if args.fleet is not None:
        plan = json.loads((args.fleet / 'fleet_plan.json').read_text())
        start_s = plan['setup_s'] if args.start_s is None else args.start_s
        end_s = plan['service_end_s'] if args.end_s is None else args.end_s
    else:
        if args.start_s is None or args.end_s is None:
            raise ValueError('Provide --fleet or both --start-s and --end-s')
        start_s, end_s = args.start_s, args.end_s
    manifest = build_catalog(args.gtfs, args.paths, args.timings, args.output, start_s=start_s, end_s=end_s)
    print(json.dumps({k: v for k, v in manifest.items() if k != 'source_sha256'}, indent=2))


if __name__ == '__main__':
    main()
