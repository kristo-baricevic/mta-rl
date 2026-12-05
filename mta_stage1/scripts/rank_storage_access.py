"""Prefer parking positions that obstruct fewer other declared yard exits."""
import argparse,json,shutil
from pathlib import Path
from collections import defaultdict
import pyarrow as pa
import pyarrow.parquet as pq

def build(fleet,timings,output):
    slots=json.loads((fleet/'initial_position_candidates.json').read_text())
    by_part=defaultdict(list)
    for s in slots:by_part[s['part_id']].append(s)
    manifest=json.loads((timings/'manifest.json').read_text());source=Path(manifest['source_directory'])
    rows=pq.read_table(timings/'timings.parquet').to_pylist();putins={r['id']:r for r in rows if r['kind']=='put_in'}
    obstructed=defaultdict(set)
    for name in sorted({r['file'] for r in putins.values()}):
        for r in json.loads((source/name).read_text()):
            if r['id'] not in putins:continue
            origin=putins[r['id']]['from_slot']
            for phase in r['phases']:
                for seg in phase['segments']:
                    lo,hi=sorted((seg['from_m'],seg['to_m']))
                    for slot in by_part[seg['part_id']]:
                        if slot['id']!=origin and min(hi,slot['protected_to_m'])>max(lo,slot['protected_from_m'])+1e-6:
                            obstructed[slot['id']].add(origin)
    for r in rows:r['access_obstructions']=len(obstructed.get(r.get('to_slot'),())) if r['kind']=='lay_up' else 0
    output.mkdir(parents=True,exist_ok=False)
    pq.write_table(pa.Table.from_pylist(rows),output/'timings.parquet');shutil.copyfile(timings/'manifest.json',output/'manifest.json')
    (output/'access_audit.json').write_text(json.dumps({s:sorted(v) for s,v in obstructed.items()},indent=2))
    print(json.dumps(dict(positions=len(slots),positions_obstructing_other_exits=len(obstructed))))

if __name__=='__main__':
    p=argparse.ArgumentParser()
    for k in ['fleet','timings','output']:p.add_argument('--'+k,type=Path,required=True)
    a=p.parse_args();build(a.fleet,a.timings,a.output)
