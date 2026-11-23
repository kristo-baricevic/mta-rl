"""Compare paired runs and check every completed platform claim."""
from pathlib import Path
import json
import pyarrow.parquet as pq
from summarize_punctuality import summarize

ROOT=Path(__file__).resolve().parents[1]

def inspect(folder):
    moves=pq.read_table(folder/'movements.parquet').to_pylist()
    claims=json.loads((folder/'terminal_claims.json').read_text())
    previous={};checks=[]
    for claim in claims:
        v=claim['vehicle_id'];name=claim['movement'];arrival=claim['platform_arrival_s']
        assert arrival is not None
        stage=next(m for m in moves if m['vehicle_id']==v and m['label']==name+':stage'
            and m['start_s']==claim['stage_start_s'])
        entering=next(m for m in moves if m['vehicle_id']==v and m['label']==name+':platform'
            and m['start_s']==claim['platform_move_start_s'])
        assert entering['start_s']>=stage['end_s']+60-1e-6
        assert entering['end_s']==arrival
        next_departure=min(m['motion_start_s'] for m in moves if m['vehicle_id']==v
            and m['label'].startswith('service:') and m['label'].endswith(':0')
            and m['motion_start_s']>=arrival)
        assert next_departure>=arrival+120-1e-6
        platform=tuple(claim['platform'])
        assert previous.get(platform,float('-inf'))<=claim['stage_start_s']
        previous[platform]=arrival
        checks.append(dict(vehicle_id=v,movement=name,
            intermediate_wait_s=entering['start_s']-stage['end_s'],
            terminal_preparation_and_wait_s=next_departure-arrival))
    summary=json.loads((folder/'summary.json').read_text())
    assert not summary['terminal_coordination']['open_claims']
    assert not summary['terminal_coordination']['pending_exit_requests']
    return checks

if __name__=='__main__':
    out=ROOT/'coordination_investigation';result={}
    for profile in ['base_10mph','comparison_15mph']:
        name=f'{profile}_24h';before=out/'before'/name;after=ROOT/'physical_results'/name
        checks=inspect(after)
        a={r['instance_id']:r for r in pq.read_table(before/'trips.parquet').to_pylist()}
        b={r['instance_id']:r for r in pq.read_table(after/'trips.parquet').to_pylist()}
        assert a.keys()==b.keys()
        for iid in a:
            assert all(a[iid][k]==b[iid][k] for k in ['vehicle_id','requested_departure_s','requested_arrival_s','origin','destination'])
        delta=[b[i]['arrival_delay_s']-a[i]['arrival_delay_s'] for i in a]
        ah=json.loads((before/'inputs_sha256.json').read_text());bh=json.loads((after/'inputs_sha256.json').read_text())
        changed=[k for k in ah if ah[k]!=bh[k]]
        assert not any(k.startswith(('configs/','data/')) for k in changed)
        result[profile]=dict(before=summarize(before),after=summarize(after),
            trips_improved=sum(d<-1e-6 for d in delta),trips_worsened=sum(d>1e-6 for d in delta),
            trips_unchanged=sum(abs(d)<=1e-6 for d in delta),
            largest_improvement_s=-min(delta),largest_worsening_s=max(delta),
            requested_trips_and_assignments_unchanged=True,changed_existing_runtime_files=changed,
            checked_platform_claims=len(checks))
        (out/f'{profile}_claim_checks.json').write_text(json.dumps(checks,indent=2)+'\n')
    (out/'comparison.json').write_text(json.dumps(result,indent=2)+'\n')
    print(json.dumps(result,indent=2))
