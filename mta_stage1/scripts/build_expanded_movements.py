"""Materialize terminal reversals and finite storage from approved geometry."""
import argparse
from collections import defaultdict,Counter
import hashlib
import json
from pathlib import Path
import pyarrow.parquet as pq
import shapely
from expanded_connectors import ContactGraph
from expanded_movements import MovementPlanner,parking_positions,clear_position,reversal_positions
from expanded_operating import load_profiles
from prescribed_routes import point_key

ROOT=Path(__file__).resolve().parents[1]


# Grade-separated lower-level relay tracks under 75 Av / Kew Gardens
# where upper-level station_track_candidates must not place barriers.
LOWER_LEVEL_RELAY_PARTS={'IND-D-5::part1','IND-D-6::part0','IND-D-7::part0','IND-D-8::part0'}


def station_area_boundaries(candidates,platforms,exclude_parts=LOWER_LEVEL_RELAY_PARTS):
    chains=defaultdict(set)
    for p in platforms:chains[p['platform_id'][:-1]].add(p['part_id'].split('::')[0].rsplit('-',1)[0])
    return [dict(part_id=r['part_id'],centre_m=r['offset_along_geometry_m'],platform_id=r['station_id']+'X')
            for r in candidates if r['physical_route_id'].rsplit('-',1)[0] in chains[r['station_id']]
            and r['part_id'] not in exclude_parts]


def terminal_reversal_positions(graph,points,station,train_length,margin,station_locations=None,complex_by_station=None):
    """Terminal area ends at the next known passenger platform on each track.

    This constructs a labeled research relay position, not a surveyed operating
    point. No other passenger station can be passed to obtain reversal room.
    """
    home=[p for p in points if p['platform_id'][:-1]==station]
    complexes=complex_by_station or {};home_complex=complexes.get(station,station)
    barriers={(p['part_id'],round(p['centre_m'],6)) for p in (station_locations or points)
              if complexes.get(p['platform_id'][:-1],p['platform_id'][:-1])!=home_complex}
    candidates=reversal_positions(graph,barriers,train_length=train_length,margin=margin)
    candidates.update((p['part_id'],round(p['centre_m'],6)) for p in home)
    candidates={p for p in candidates if clear_position(graph,*p,train_length,margin)}
    planner=MovementPlanner(graph,barriers)
    adj=planner.adjacency([*candidates,*[(p['part_id'],round(p['centre_m'],6)) for p in home]])
    pending=[(p['part_id'],round(p['centre_m'],6)) for p in home];visited=set(pending)
    while pending:
        node=pending.pop()
        if node in barriers:continue
        for other,_ in adj[node]:
            if other not in visited:visited.add(other);pending.append(other)
    intervals=defaultdict(list)
    for node in visited-barriers:
        for other,cost in adj[node]:
            if cost and other in visited-barriers and node[1]<other[1]:intervals[node[0]].append((node[1],other[1]))
    planner.terminal_intervals={}
    for part,spans in intervals.items():
        merged=[]
        for a,b in sorted(spans):
            if merged and a<=merged[-1][1]+1e-5:merged[-1][1]=max(b,merged[-1][1])
            else:merged.append([a,b])
        planner.terminal_intervals[part]=merged
    return planner,sorted(candidates & (visited-barriers))


def build(paths,output):
    output.mkdir(parents=True,exist_ok=False)
    parts_file=ROOT/'data/all_track_parts.parquet';config=load_profiles()
    parts={r['part_id']:r for r in pq.read_table(parts_file).to_pylist()}
    graph=ContactGraph({k:shapely.from_wkb(r['wkb_native']) for k,r in parts.items()})
    candidate_file=ROOT.parent/'runs/plan_correction_20261203/expanded_input_review/station_track_candidates.parquet'
    station_file=ROOT/'data/official_station_records.parquet'
    complexes={r['gtfs_stop_id']:r['complex_id'] for r in pq.read_table(station_file).to_pylist()}
    records=[json.loads(p.read_text()) for p in sorted(paths.glob('p_*.json'))]
    if not records or any(not r['resolved'] for r in records):raise ValueError('All service paths must resolve first')
    platforms={};endpoints={};used_parts=set()
    for r in records:
        cls=config['service_classes'][r['service']]
        for p in r['chosen']['points']:platforms[(p['platform_id'],point_key(p))]=p
        used_parts.update(s['part_id'] for l in r['chosen']['legs'] for s in l['segments'])
        for role,p in [('departure',r['chosen']['points'][0]),('arrival',r['chosen']['points'][-1])]:
            key=(cls,p['platform_id'],point_key(p))
            if key not in endpoints:
                identifier=hashlib.sha256(json.dumps(key).encode()).hexdigest()[:16]
                endpoints[key]=dict(id=identifier,vehicle_class=cls,services=[],roles=[],point=p,patterns=[])
            row=endpoints[key]
            if r['service'] not in row['services']:row['services'].append(r['service'])
            if role not in row['roles']:row['roles'].append(role)
            row['patterns'].append(dict(pattern_id=r['pattern_id'],role=role))
    station_locations=station_area_boundaries(pq.read_table(candidate_file).to_pylist(),platforms.values())
    operating={r['name']:r['value'] for r in config['operating']};margin=operating['protection_margin']
    dimensions={k:next(p['value'] for p in v['parameters'] if p['name']=='length') for k,v in config['classes'].items()}
    storage_config=ROOT/'configs/expanded_storage_areas.json';areas=json.loads(storage_config.read_text())['areas']
    yard_file=ROOT.parent/'runs/expanded_setup_20261203/operating_evidence/secondary_yards.json'
    evidence={r['name']:r for r in json.loads(yard_file.read_text())}
    slots=[];storage_report=[]
    for area in areas:
        # A single common slot layout prevents different vehicle classes from
        # receiving overlapping parking space on the same physical track.
        length=max(dimensions[k] for k in area['classes'])
        if 'parts' in area:
            allowed_parts=set(area['parts'])
            included=[k for k in parts if k in allowed_parts and k not in used_parts]
        else:
            excluded_parts=set(area.get('exclude_parts',()))
            included=[k for k,p in parts.items() if any(p['physical_route_id'].startswith(prefix) for prefix in area['prefixes']) and k not in used_parts and k not in excluded_parts]
        found=parking_positions(graph,included,train_length=length,margin=margin)
        excl=area.get('exclude_spans',{})
        if excl:
            found=[s for s in found if not any(min(s['protected_to_m'],hi)>max(s['protected_from_m'],lo)+1e-6 for lo,hi in excl.get(s['part_id'],()))]
        for s in found:s.update(area=area['name'],compatible_classes=area['classes'],entry_exit_verified=False)
        slots.extend(found)
        storage_report.append(dict(area=area['name'],slots=len(found),reported_capacity_trains=evidence.get(area['name'],{}).get('cap_trains'),
            capacity_note='Geometry slots, not fleet capacity until entry/exit movements and conflicts are validated'))
    (output/'storage_positions.json').write_text(json.dumps(slots,indent=2))
    (output/'storage_capacity.json').write_text(json.dumps(storage_report,indent=2))
    endpoint_rows=sorted(endpoints.values(),key=lambda r:r['id'])
    (output/'endpoints.json').write_text(json.dumps(endpoint_rows,indent=2))
    groups=defaultdict(list)
    for r in endpoint_rows:groups[r['vehicle_class'],r['point']['platform_id'][:-1]].append(r)
    movements=[];unresolved=[];permissions=[]
    yard_prefixes=tuple(pr for a in areas for pr in a.get('prefixes',()))
    slots_by_part=defaultdict(list)
    for s in slots:slots_by_part[s['part_id']].append((s['protected_from_m'],s['protected_to_m']))
    for i,((cls,station),rows) in enumerate(sorted(groups.items()),1):
        planner,turns=terminal_reversal_positions(graph,list(platforms.values()),station,dimensions[cls],margin,station_locations,complexes)
        half=dimensions[cls]/2+margin/2
        turns=[p for p in turns if not p[0].startswith(yard_prefixes)
               and not any(min(p[1]+half,hi)>max(p[1]-half,lo)+1e-6 for lo,hi in slots_by_part.get(p[0],()))]
        permissions.append(dict(vehicle_class=cls,station=station,positions=turns,
            bidirectional_intervals=planner.terminal_intervals,
            basis='Approved terminal relay model: full train clears contacts; cannot pass another passenger station'))
        for a in rows:
            if 'arrival' not in a['roles']:continue
            for b in rows:
                if 'departure' not in b['roles']:continue
                result=planner.route(a['point'],b['point'],turns,train_length=dimensions[cls],margin=margin,
                                     preparation_s=operating['terminal_preparation'],
                                     reversal_penalty_m=1200.0,contact_penalty_m=0.01)
                row=dict(id=f"turn:{a['id']}:{b['id']}",vehicle_class=cls,station=station,from_endpoint=a['id'],to_endpoint=b['id'])
                if result is None:unresolved.append(row)
                else:movements.append(dict(row,**result))
        print(json.dumps(dict(terminal_groups=i,of=len(groups),turnbacks=len(movements),unresolved=len(unresolved))),flush=True)
    for name,rows in [('terminal_movements',movements),('terminal_reversal_permissions',permissions),('unresolved_terminal_pairs',unresolved)]:
        (output/(name+'.json')).write_text(json.dumps(rows,indent=2))
    files=[parts_file,candidate_file,station_file,storage_config,yard_file,paths/'coverage.json',ROOT/'configs/expanded_operating_assumptions.json',Path(__file__),Path(__file__).with_name('expanded_movements.py')]
    report=dict(terminal_groups=len(groups),terminal_endpoints=len(endpoint_rows),turnbacks=len(movements),
        unresolved_terminal_pairs=len(unresolved),concrete_parking_positions=len(slots),
        ready_for_fleet=False,remaining='Storage entry/exit paths, vehicle assignment and physical execution',
        source_sha256={str(p):hashlib.sha256(p.read_bytes()).hexdigest() for p in files})
    (output/'coverage.json').write_text(json.dumps(report,indent=2));return report


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--paths',type=Path,required=True);p.add_argument('--output-dir',type=Path,required=True)
    a=p.parse_args();build(a.paths,a.output_dir)
