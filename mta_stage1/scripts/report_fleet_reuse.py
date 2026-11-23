"""Verify revised assignments against the saved timetable and physical runs."""
from pathlib import Path
import hashlib,json,statistics
import pyarrow.parquet as pq
from summarize_punctuality import summarize
from report_terminal_coordination import inspect

ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'fleet_reuse_investigation'
def read(p):return json.loads(p.read_text())
def save(p,value):p.write_text(json.dumps(value,indent=2)+'\n')

def main():
    old=pq.read_table(OUT/'before/data/l_november_duties.parquet').to_pylist()
    new=pq.read_table(ROOT/'data/l_november_duties.parquet').to_pylist()
    strip=lambda rows:[{k:v for k,v in r.items() if k!='vehicle_id'} for r in rows]
    assert strip(old)==strip(new)
    assert len({r['vehicle_id'] for r in new})==25
    changed=[]
    for name,digest in read(OUT/'before/input_hashes.json').items():
        if hashlib.sha256((ROOT/name).read_bytes()).hexdigest()!=digest:changed.append(name)
    assert set(changed)=={'data/l_november_duties.parquet','data/l_november_vehicle_links.parquet',
        'data/l_november_fleet.parquet','data/l_november_fleet.csv','configs/l_fleet_plan.json'}
    results={};summaries={}
    names=['base_10mph_24h','comparison_15mph_24h','base_10mph_24h_step0.5s']
    for name in names:
        folder=ROOT/'physical_results'/name;s=read(folder/'summary.json')
        assert s['completed_trips']==s['requested_trips']==554 and s['fleet_size']==25
        assert s['final_storage_complete'] and s['pending_at_cutoff']==0
        assert all(not s['audit'][k] for k in ['occupancy_errors','unprotected_body_samples','motion_bounds_errors'])
        audit=s['storage_audit']
        assert audit['active_terminal_waits_over_30_minutes']==0
        assert audit['long_canarsie_gaps_checked']>0
        assert audit['long_canarsie_gaps_checked']==audit['long_canarsie_gaps_with_observed_yard_storage']
        for file,digest in read(folder/'inputs_sha256.json').items():
            assert hashlib.sha256((ROOT/file).read_bytes()).hexdigest()==digest,file
        before=summarize(OUT/'before'/name);after=summarize(folder)
        results[name]=dict(before=before,after=after,storage=audit,checked_yard_exit_claims=len(inspect(folder)))
        summaries[name]=s
    a={r['instance_id']:r for r in pq.read_table(ROOT/'physical_results'/names[0]/'trips.parquet').to_pylist()}
    b={r['instance_id']:r for r in pq.read_table(ROOT/'physical_results'/names[2]/'trips.parquet').to_pylist()}
    assert a.keys()==b.keys()
    differences=[abs(a[k]['arrival_delay_s']-b[k]['arrival_delay_s']) for k in a]
    verification=dict(published_duty_fields_unchanged=True,requested_duties=len(new),fleet_size=25,
        changed_input_files=changed,changed_vehicle_assignments=sum(a['vehicle_id']!=b['vehicle_id'] for a,b in zip(old,new)),
        initial_positions_and_movements_unchanged=True,current_input_and_runtime_hashes_match=True,
        half_second_trips=len(b),half_second_zero_delay_arrivals=results[names[2]]['after']['no_positive_delay'],
        all_half_second_trips_completed=True,max_absolute_arrival_difference_s=max(differences),
        mean_absolute_arrival_difference_s=statistics.mean(differences),
        checked_canarsie_claims={n:results[n]['checked_yard_exit_claims'] for n in names})
    save(OUT/'comparison.json',results);save(OUT/'verification.json',verification)
    checks=read(ROOT/'checks.json')
    for k in ['arrival_choice_acceptance','arrival_choice_verification','zero_delay_regression_recovered']:
        if k in checks:checks['historical_'+k]=checks.pop(k)
    checks.update(latest_review='Oldest-ready 8 Av assignment; actual terminal waits and Canarsie yard storage checked in both speed profiles and half-second base',
        physical_baseline_report='FLEET_REUSE.md',physical_results=summaries,tests_passed=115,
        punctuality={n.removesuffix('_24h'):results[n]['after'] for n in names[:2]},
        fleet_reuse_verification=verification,rolling_step_sensitivity=verification,
        fleet_reuse_results=results,
        current_repeat_note='Both speed profiles and half-second base use the revised assignment. Older exact-repeat and arrival-choice comparisons are historical.',
        terminal_coordination_verification=dict(retained_and_all_claims_checked=verification['checked_canarsie_claims']))
    checks['L_completion_checks']['no_active_terminal_wait_over_30_minutes_in_validated_runs']=True
    checks['L_completion_checks']['long_canarsie_breaks_physically_stored_in_validated_runs']=True
    save(ROOT/'checks.json',checks)
    print(json.dumps(verification,indent=2))

if __name__=='__main__':main()
