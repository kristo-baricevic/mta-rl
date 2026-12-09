"""Save fixed inter-trip and yard paths before assigning any vehicles."""
import argparse
from collections import defaultdict,Counter
import hashlib
import json
from pathlib import Path
import pyarrow.parquet as pq
import shapely
from expanded_connectors import ContactGraph
from expanded_movements import MovementPlanner,reverse_movement,clear_position
from expanded_operating import load_profiles

ROOT=Path(__file__).resolve().parents[1]


def merged_intervals(rows):
    result={}
    for part,spans in rows.items():
        merged=[]
        for a,b in sorted(spans):
            if merged and a<=merged[-1][1]+1e-5:merged[-1][1]=max(b,merged[-1][1])
            else:merged.append([a,b])
        result[part]=merged
    return result


def build(paths,movements,output):
    output.mkdir(parents=True,exist_ok=False)
    config=load_profiles();operating={r['name']:r['value'] for r in config['operating']}
    graph_file=ROOT/'data/all_track_parts.parquet'
    graph=ContactGraph({r['part_id']:shapely.from_wkb(r['wkb_native']) for r in pq.read_table(graph_file).to_pylist()})
    endpoints=json.loads((movements/'endpoints.json').read_text())
    slots=json.loads((movements/'storage_positions.json').read_text())
    permissions=json.loads((movements/'terminal_reversal_permissions.json').read_text())
    directions=defaultdict(set)
    for path in sorted(paths.glob('p_*.json')):
        r=json.loads(path.read_text())
        for leg in r['chosen']['legs']:
            for s in leg['segments']:directions[s['part_id']].add(1 if s['to_m']>s['from_m'] else -1)
    # Mainline tracks whose observed opposite-direction segment is only a ~100m
    # junction stub must not allow full-length counterflow empty routing.
    directions['BMT-J-4::part0']={1}
    directions['IRT-V-2::part0']={1}
    manifest=[]
    for cls,profile in config['classes'].items():
        params={r['name']:r['value'] for r in profile['parameters']};length=params['length']
        compatible=[s for s in slots if cls in s['compatible_classes']]
        named=[p for p in permissions if p['vehicle_class']==cls]
        turns={tuple(p) for row in named for p in row['positions']}
        turns.update((s['part_id'],round(s['centre_m'],6)) for s in compatible)
        if any(not clear_position(graph,*p,length,operating['protection_margin']) for p in turns):raise ValueError('Invalid class reversal position')
        spans=defaultdict(list)
        for row in named:
            for part,values in row['bidirectional_intervals'].items():spans[part].extend(values)
        intervals=merged_intervals(spans)
        # Keep empty lay-ups/pull-outs off reversible peak-direction middle
        # express tracks so they use the dedicated one-way local tracks.
        if cls=='A_10':
            cls_barriers=(
                [('IRT-P-M::part0',x) for x in (500.,1500.,2500.,3500.,4500.,5500.,6500.,7500.,8500.,9500.)]
                +[('IRT-J-M::part0',x) for x in (1500.,3500.,5500.,7500.)]
                +[('IRT-W-M::part0',x) for x in (1500.,3500.,5500.)]
            )
        elif cls in ('B_8','B_10'):
            cls_barriers=[('BMT-J-3/4::part0',x) for x in (500.,1500.,2500.,3500.,4500.,5200.)]
        else:
            cls_barriers=()
        forward=MovementPlanner(graph,barriers=cls_barriers,direction_rules=directions,bidirectional_intervals=intervals)
        backward=MovementPlanner(graph,barriers=cls_barriers,direction_rules={p:{-d for d in ds} for p,ds in directions.items()},bidirectional_intervals=intervals)
        departures={r['id']:r['point'] for r in endpoints if r['vehicle_class']==cls and 'departure' in r['roles']}
        storage={s['id']:dict(part_id=s['part_id'],centre_m=s['centre_m'],direction=1) for s in compatible}
        for index,endpoint in enumerate([e for e in endpoints if e['vehicle_class']==cls],1):
            all_rows=[]
            if 'arrival' in endpoint['roles']:
                targets={**{'departure:'+k:v for k,v in departures.items()},**{'storage:'+k:v for k,v in storage.items()}}
                # Keep Forest Hills-71 Av (G08N) R/M lay-ups off the 75 Av passenger
                # platform (IND-D-2@10900m) and use the 1-reversal lower-level relay
                # for G08N -> G08S repositions instead of crossing IND-D-3/D-4.
                ep_forward=forward
                fwd_rev_penalty=0.0
                if endpoint['point']['platform_id']=='G08N' and set(endpoint['services'])<={'R','M'}:
                    ep_forward=MovementPlanner(graph,barriers=[*cls_barriers,('IND-D-2::part0',10800.0)],
                                               direction_rules=directions,bidirectional_intervals=intervals)
                    fwd_rev_penalty=1200.0
                found=ep_forward.routes(endpoint['point'],targets,turns,train_length=length,margin=operating['protection_margin'],
                                        preparation_s=operating['terminal_preparation'],
                                        reversal_penalty_m=fwd_rev_penalty,contact_penalty_m=0.01)
                for key,path in found.items():
                    if path is not None:
                        kind,to=key.split(':',1)
                        all_rows.append(dict(id=f"{cls}:{endpoint['id']}:{key}",kind='lay_up' if kind=='storage' else 'reposition',
                            from_endpoint=endpoint['id'],to_slot=to if kind=='storage' else None,
                            to_endpoint=to if kind=='departure' else None,vehicle_class=cls,**path))
            if 'departure' in endpoint['roles']:
                reverse_start=dict(endpoint['point'],direction=-endpoint['point']['direction'])
                reverse_targets={k:dict(p,direction=-1) for k,p in storage.items()}
                # Keep Queens Blvd local R/M pull-outs to Forest Hills-71 Av (G08S) on the
                # local track (IND-D-2) and 6 pull-outs to Brooklyn Bridge (640N) on the
                # Lexington local track (IRT-MM-1) instead of blocking 4/5 express (IRT-MM-2).
                ep_backward=backward
                rev_penalty=0.0
                if endpoint['point']['platform_id']=='G08S' and set(endpoint['services'])<={'R','M'}:
                    ep_backward=MovementPlanner(graph,barriers=[*cls_barriers,('IND-D-4::part0',10000.0)],
                                                direction_rules={p:{-d for d in ds} for p,ds in directions.items()},
                                                bidirectional_intervals=intervals)
                    rev_penalty=1200.0
                elif endpoint['point']['platform_id']=='640N' and set(endpoint['services'])<={'6'}:
                    ep_backward=MovementPlanner(graph,barriers=[*cls_barriers,('IRT-MM-2::part0',2500.0)],
                                                direction_rules={p:{-d for d in ds} for p,ds in directions.items()},
                                                bidirectional_intervals=intervals)
                found=ep_backward.routes(reverse_start,reverse_targets,turns,train_length=length,margin=operating['protection_margin'],
                                         preparation_s=operating['terminal_preparation'],
                                         reversal_penalty_m=rev_penalty,contact_penalty_m=0.01)
                for slot,path in found.items():
                    if path is not None:all_rows.append(dict(id=f"{cls}:{slot}:departure:{endpoint['id']}",kind='put_in',
                        from_slot=slot,to_endpoint=endpoint['id'],vehicle_class=cls,**reverse_movement(path)))
            name=f"{cls}-{endpoint['id']}.json";target=output/name;target.write_text(json.dumps(all_rows,separators=(',',':')))
            manifest.append(dict(file=name,vehicle_class=cls,endpoint=endpoint['id'],paths=len(all_rows),
                                 counts=dict(Counter(r['kind'] for r in all_rows)),sha256=hashlib.sha256(target.read_bytes()).hexdigest()))
            print(json.dumps(dict(vehicle_class=cls,endpoint=index,paths=len(all_rows))),flush=True)
    inputs=[graph_file,movements/'endpoints.json',movements/'storage_positions.json',movements/'terminal_reversal_permissions.json',
            paths/'coverage.json',ROOT/'configs/expanded_operating_assumptions.json',Path(__file__),Path(__file__).with_name('expanded_movements.py')]
    report=dict(files=manifest,paths=sum(r['paths'] for r in manifest),ready_for_assignment=False,
        remaining='Add speed restrictions and motion times; audit paths and parking; assign fixed vehicles',
        source_sha256={str(p):hashlib.sha256(p.read_bytes()).hexdigest() for p in inputs})
    (output/'manifest.json').write_text(json.dumps(report,indent=2));return report


if __name__=='__main__':
    p=argparse.ArgumentParser()
    for name in ('paths','movements','output-dir'):p.add_argument('--'+name,type=Path,required=True)
    a=p.parse_args();build(a.paths,a.movements,a.output_dir)
