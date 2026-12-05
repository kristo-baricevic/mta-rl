"""Retain prescribed stops/control tracks while rejecting opposing-track shortcuts."""
import argparse,copy,hashlib,json
from collections import defaultdict
from pathlib import Path
import pyarrow.parquet as pq
import shapely
from expanded_connectors import ContactGraph
from prescribed_routes import PrescribedRoutes
from audit_prescribed_routes import audit_path
from expanded_operating import load_profiles

ROOT=Path(__file__).resolve().parents[1]


def build(source,output):
    output.mkdir(parents=True,exist_ok=False)
    records={p.stem:json.loads(p.read_text()) for p in source.glob('p_*.json')}
    directions=defaultdict(set)
    for r in records.values():
        for p in r['chosen']['points']:directions[p['part_id']].add(p['direction'])
    coverage=json.loads((source/'coverage.json').read_text())
    variant_file=next(Path(p) for p in coverage['source_sha256'] if p.endswith('/paths.parquet'))
    variants={r['variant_id']:r for r in pq.read_table(variant_file).to_pylist()}
    unlocated=json.loads((source/'unlocated_operating_points.json').read_text())
    templates={r['trip_id']:r['pattern_id'] for r in pq.read_table(ROOT/'data/trip_templates.parquet').to_pylist()}
    cap=next(r['value'] for r in load_profiles()['operating'] if r['name']=='mainline_speed_cap')
    times=defaultdict(list);bounds={}
    for r in pq.read_table(ROOT/'data/stop_times.parquet').to_pylist():times[r['trip_id']].append(r)
    for tid,rows in times.items():
        rows.sort(key=lambda r:r['stop_sequence'])
        for a,b in zip(rows,rows[1:]):
            key=(templates[tid],a['stop_id'],b['stop_id'])
            bounds[key]=max(bounds.get(key,0),cap*(b['arrival_s']-a['departure_s']))
    graph=ContactGraph({r['part_id']:shapely.from_wkb(r['wkb_native']) for r in pq.read_table(ROOT/'data/all_track_parts.parquet').to_pylist()})
    planner=PrescribedRoutes(graph,directions);changes=[];failures=[]
    for name,original in sorted(records.items()):
        r=copy.deepcopy(original);chosen=r['chosen'];points=chosen['points'];requirements=defaultdict(list)
        variant=variants[chosen['variant_id']];indices={p[:-1]:i for i,p in enumerate(r['platform_ids'])};index=None
        for control in variant['historical_track_sequence']:
            if control['location'] in indices:index=indices[control['location']]
            elif index is not None:
                key='|'.join((r['service'],control['location'],control['track']))
                if key in unlocated:requirements[index].append(set(unlocated[key]['candidate_parts']))
        for i,(a,b,leg) in enumerate(zip(points,points[1:],chosen['legs'])):
            wrong=[s for s in leg['segments'] if s['part_id'] in directions and
                   (1 if s['to_m']>s['from_m'] else -1) not in directions[s['part_id']]]
            if not wrong:continue
            controls=[[p] for p in leg.get('control_points',[])]
            result=planner.solve([[a],[b]],[bounds[name,a['platform_id'],b['platform_id']]],
                                 [controls],track_constraints=[requirements[i]])
            if result is None:
                failures.append(dict(pattern=name,leg=i,from_platform=a['platform_id'],to_platform=b['platform_id'],wrong_parts=[s['part_id'] for s in wrong]));continue
            fixed=result['legs'][0];chosen['legs'][i]=fixed
            changes.append(dict(pattern=name,service=r['service'],leg=i,old_length_m=leg['length_m'],new_length_m=fixed['length_m'],
                wrong_parts=[s['part_id'] for s in wrong],old_parts=[s['part_id'] for s in leg['segments']],new_parts=[s['part_id'] for s in fixed['segments']]))
        chosen['length_m']=sum(leg['length_m'] for leg in chosen['legs']);audit_path(r,graph)
        (output/(name+'.json')).write_text(json.dumps(r,indent=2))
    for name in ('measurement_recheck.json','unlocated_operating_points.json'):(output/name).write_bytes((source/name).read_bytes())
    report=dict(changes=changes,unresolved=failures,direction_basis='directions at prescribed passenger platforms in the same source-backed path set',
                directions={p:sorted(ds) for p,ds in directions.items()},timetable_changed=False)
    (output/'direction_audit.json').write_text(json.dumps(report,indent=2))
    coverage.update(direction_corrections=len(changes),direction_unresolved=len(failures),
        direction_source=str(source.resolve()),simulation_ready=False)
    coverage['source_sha256'][str(Path(__file__).resolve())]=hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
    (output/'coverage.json').write_text(json.dumps(coverage,indent=2))
    print(json.dumps(dict(corrected_legs=len(changes),unresolved=failures),indent=2),flush=True)
    if failures:raise ValueError('Opposing-track paths remain unresolved')


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--source',type=Path,required=True);p.add_argument('--output-dir',type=Path,required=True)
    a=p.parse_args();build(a.source,a.output_dir)
