"""Audit and time the saved empty movements without duplicating their geometry."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import pyarrow as pa
import pyarrow.parquet as pq
import shapely
from expanded_motion import time_movement
from expanded_operating import load_profiles
from expanded_connectors import ContactGraph

ROOT=Path(__file__).resolve().parents[1]


def build(source,output):
    output.mkdir(parents=True,exist_ok=False)
    config=load_profiles();op={r['name']:r['value'] for r in config['operating']}
    classes={name:{r['name']:r['value'] for r in row['parameters']} for name,row in config['classes'].items()}
    parts=pq.read_table(ROOT/'data/all_track_parts.parquet').to_pylist()
    graph=ContactGraph({r['part_id']:shapely.from_wkb(r['wkb_native']) for r in parts})
    # Source connector names contain both switch-end identifiers separated by
    # underscores (the same convention used in the existing L input builder).
    switches={r['part_id'] for r in parts if '_' in r['physical_route_id']}
    checked=set();timings=[];files=[]
    for item in json.loads((source/'manifest.json').read_text())['files']:
        path=source/item['file'];raw=path.read_bytes()
        if hashlib.sha256(raw).hexdigest()!=item['sha256']:raise ValueError('Changed movement input')
        for row in json.loads(raw):
            params=classes[row['vehicle_class']]
            for phase in row['phases']:
                for s in phase['segments']:
                    if not -1e-5<=min(s['from_m'],s['to_m'])<=max(s['from_m'],s['to_m'])<=max(graph.cuts[s['part_id']])+1e-5:
                        raise ValueError('Movement outside source geometry')
                for c in phase['contacts']:
                    a=(c['from_part'],round(c['from_m'],6));b=(c['to_part'],round(c['to_m'],6))
                    key=(a,b)
                    if key not in checked:
                        if not any(n==b and cost==0 for n,cost in graph.adj[a]):raise ValueError('Invented contact')
                        checked.add(key)
            result=time_movement(row,switches,params['length'],op['mainline_speed_cap'],
                                 op['switch_speed_cap']*.44704,params['acceleration'],params['braking'],
                                 minimum_preparation_s=op['terminal_preparation'] if row['kind']=='reposition' else 0,
                                 minimum_initial_pause_s=op['minimum_station_stop'] if row['kind'] in ('lay_up','reposition') else 0)
            timings.append({k:result.get(k) for k in ('id','kind','vehicle_class','from_endpoint','to_endpoint',
                'from_slot','to_slot','length_m','reversals','motion_seconds','preparation_seconds','additional_preparation_s','planning_seconds')}|
                dict(file=item['file']))
        files.append(dict(file=item['file'],sha256=item['sha256']))
        print(json.dumps(dict(files=len(files),paths=len(timings))),flush=True)
    if len({r['id'] for r in timings})!=len(timings):raise ValueError('Duplicate movement identifiers')
    pq.write_table(pa.Table.from_pylist(timings),output/'timings.parquet',compression='zstd')
    report=dict(paths=len(timings),counts=dict(Counter(r['kind'] for r in timings)),
        exact_source_contacts_checked=len(checked),source_directory=str(source.resolve()),files=files,
        switch_parts=sorted(switches),switch_rule='named_source_switch_connector_plus_half_train_at_each_end',
        timing_scope='clear_track_continuous_motion; contention and long-route execution remain to test',
        physical_execution_verified=False,
        source_sha256={str(p):hashlib.sha256(p.read_bytes()).hexdigest() for p in (source/'manifest.json',
            ROOT/'configs/expanded_operating_assumptions.json',Path(__file__),Path(__file__).with_name('expanded_motion.py'))})
    (output/'manifest.json').write_text(json.dumps(report,indent=2));return report


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--source',required=True,type=Path);p.add_argument('--output-dir',required=True,type=Path)
    a=p.parse_args();build(a.source,a.output_dir)
