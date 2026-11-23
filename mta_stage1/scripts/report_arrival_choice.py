"""Check exact punctuality and large delays against both earlier baselines."""
from pathlib import Path
import json
import pyarrow.parquet as pq
from summarize_punctuality import summarize

ROOT=Path(__file__).resolve().parents[1]

if __name__=='__main__':
    out=ROOT/'arrival_choice_investigation';report={}
    for profile in ['base_10mph','comparison_15mph']:
        name=f'{profile}_24h'
        uncoordinated=ROOT/'coordination_investigation/before'/name
        before=out/'before'/name;after=ROOT/'physical_results'/name
        summaries={k:summarize(p) for k,p in [('before_coordination',uncoordinated),('coordination_only',before),('fixed',after)]}
        read=lambda p:{r['instance_id']:r for r in pq.read_table(p/'trips.parquet').to_pylist()}
        original,a,b=read(uncoordinated),read(before),read(after)
        assert original.keys()==a.keys()==b.keys()
        for iid in a:
            assert all(a[iid][k]==b[iid][k] for k in ['vehicle_id','requested_departure_s','requested_arrival_s','origin','destination'])
        lost=[k for k in a if original[k]['arrival_delay_s']<=1e-6 and a[k]['arrival_delay_s']>1e-6]
        delta=[b[k]['arrival_delay_s']-a[k]['arrival_delay_s'] for k in a]
        old,new=summaries['coordination_only'],summaries['fixed']
        checks=dict(all_requested_trips_completed=new['completed']==new['requested'],
            zero_delay_count_restored=new['no_positive_delay']>=max(old['no_positive_delay'],summaries['before_coordination']['no_positive_delay']),
            worst_arrival_not_increased=new['max_delay_s']<=old['max_delay_s']+1e-6,
            worst_departure_not_increased=new['max_departure_delay_s']<=old['max_departure_delay_s']+1e-6,
            mean_arrival_not_increased=new['mean_delay_s']<=old['mean_delay_s']+1e-6,
            one_minute_arrival_count_not_reduced=new['within_one_minute']>=old['within_one_minute'])
        ah=json.loads((before/'inputs_sha256.json').read_text());bh=json.loads((after/'inputs_sha256.json').read_text())
        changed=[k for k in ah if ah[k]!=bh[k]]
        assert changed==['scripts/physical_core.py','scripts/run_physical_baseline.py'],changed
        report[profile]=dict(**summaries,checks=checks,
            previously_lost_zero_delay_trips=len(lost),recovered_lost_trips=sum(b[k]['arrival_delay_s']<=1e-6 for k in lost),
            trips_improved=sum(d<-1e-6 for d in delta),trips_worsened=sum(d>1e-6 for d in delta),
            largest_worsening_s=max(delta),changed_runtime_files=changed,
            added_runtime_files=sorted(set(bh)-set(ah)))
    (out/'comparison.json').write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps(report,indent=2))
    assert all(all(r['checks'].values()) for r in report.values()),'A requested punctuality or large-delay check failed'
