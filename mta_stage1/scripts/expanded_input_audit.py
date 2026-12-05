"""Inventory expanded-study source coverage without approving inferred tracks.

Station coordinates identify candidate nearby tracks only. Parallel tracks,
different levels, operating directions and terminal permissions need separate
review. Outputs never replace the frozen L inputs.
"""
import argparse,hashlib,json
from collections import Counter
from pathlib import Path
import pyarrow as pa
import pyarrow.parquet as pq
import shapely
from pyproj import Transformer
from data_core import SERVICES,validate_parameter

ROOT=Path(__file__).resolve().parents[1]


def audit(output):
    output.mkdir(parents=True,exist_ok=False)
    files={name:ROOT/'data'/f'{name}.parquet' for name in
        ('stops','service_patterns','all_track_parts','direct_l_transfers')}
    tables={name:pq.read_table(path).to_pylist() for name,path in files.items()}
    patterns=tables['service_patterns'];stops={r['stop_id']:r for r in tables['stops']}
    missing=sorted({s for p in patterns for s in p['stop_ids'] if s not in stops})
    if missing:raise ValueError(f'Timetable refers to missing stops: {missing}')
    parts=tables['all_track_parts']
    geometry=[shapely.force_2d(shapely.from_wkb(p['wkb_native'])) for p in parts]
    tree=shapely.STRtree(geometry);project=Transformer.from_crs(4326,2263,always_xy=True)
    station_ids=sorted({s for p in patterns for s in p['station_ids']})
    candidates=[];unmapped=[];metres_per_foot=1200/3937
    for station in station_ids:
        row=stops[station];point=shapely.Point(*project.transform(float(row['stop_lon']),float(row['stop_lat'])))
        nearby=tree.query(point.buffer(100/metres_per_foot))
        found=[]
        for index in nearby:
            line=geometry[index];distance=point.distance(line)*metres_per_foot
            if distance>100:continue
            offset=line.project(point)*metres_per_foot
            found.append(dict(station_id=station,station_name=row['stop_name'],
                part_id=parts[index]['part_id'],physical_route_id=parts[index]['physical_route_id'],
                station_centre_distance_m=distance,offset_along_geometry_m=offset,
                review_status='candidate_only',approved_for_train_movement=False))
        if not found:unmapped.append(station)
        candidates.extend(sorted(found,key=lambda r:(r['station_centre_distance_m'],r['part_id'])))
    pq.write_table(pa.Table.from_pylist(candidates),output/'station_track_candidates.parquet')
    assumptions_path=ROOT/'configs/assumptions.json'
    assumptions=json.loads(assumptions_path.read_text())
    unresolved=[dict(parameter=p['name'],scope=p['scope'],errors=validate_parameter(p))
        for p in assumptions['parameters'] if validate_parameter(p)]
    counts=Counter(p['service'] for p in patterns)
    report=dict(purpose='Expanded input review; geometry proximity does not approve train routes',
        required_services=SERVICES,service_pattern_counts=dict(sorted(counts.items())),
        missing_services=sorted(set(SERVICES)-set(counts)),missing_timetable_stops=missing,
        stations=len(station_ids),nearby_track_candidates=len(candidates),stations_without_nearby_track=unmapped,
        directed_l_transfer_links=len(tables['direct_l_transfers']),
        unresolved_parameters=unresolved,
        expanded_patterns_requiring_physical_path_review=[p['pattern_id'] for p in patterns if p['service']!='L'],
        blockers=['Expanded directional platform and physical path review',
            'Expanded vehicle and operating assumptions',
            'Finite fleet, storage and turnback assignments for connecting services',
            'Shared-track and required background-service integration',
            'Declared passenger route-choice and expanded demand coverage'],
        simulation_ready=False,
        source_sha256={str(path.relative_to(ROOT)):hashlib.sha256(path.read_bytes()).hexdigest()
            for path in [*files.values(),assumptions_path]})
    (output/'coverage.json').write_text(json.dumps(report,indent=2))
    return report


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--output-dir',type=Path,required=True)
    report=audit(parser.parse_args().output_dir)
    print(json.dumps({k:v for k,v in report.items() if k not in
        ('source_sha256','expanded_patterns_requiring_physical_path_review')},indent=2))
