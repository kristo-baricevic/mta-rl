"""Validate final-run provenance, preparation and motion-step sensitivity."""
from pathlib import Path
import hashlib,json,statistics
import pyarrow.parquet as pq
from report_terminal_coordination import inspect

ROOT=Path(__file__).resolve().parents[1]

if __name__=='__main__':
    names=['base_10mph_24h','comparison_15mph_24h','base_10mph_24h_step0.5s']
    claim_counts={}
    for name in names:
        folder=ROOT/'physical_results'/name
        hashes=json.loads((folder/'inputs_sha256.json').read_text())
        assert all(hashlib.sha256((ROOT/k).read_bytes()).hexdigest()==v for k,v in hashes.items()),name
        claim_counts[name]=len(inspect(folder))
    read=lambda name:{r['instance_id']:r for r in pq.read_table(ROOT/'physical_results'/name/'trips.parquet').to_pylist()}
    a,b=read(names[0]),read(names[2]);assert a.keys()==b.keys()
    differences=[abs(a[k]['arrival_s']-b[k]['arrival_s']) for k in a]
    assert all(r['completed'] for r in b.values())
    assert max(differences)<=1.+1e-6
    verification=dict(current_input_and_runtime_hashes_match=True,checked_canarsie_claims=claim_counts,
        half_second_trips=len(b),half_second_zero_delay_arrivals=sum(r['arrival_delay_s']<=1e-6 for r in b.values()),
        mean_absolute_arrival_difference_s=statistics.mean(differences),max_absolute_arrival_difference_s=max(differences),
        all_half_second_trips_completed=True)
    out=ROOT/'arrival_choice_investigation/verification.json'
    out.write_text(json.dumps(verification,indent=2)+'\n')
    print(json.dumps(verification,indent=2))
