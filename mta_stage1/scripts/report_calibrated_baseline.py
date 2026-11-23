"""Check accepted run provenance and summarize each day without rerunning physics."""
from pathlib import Path
from collections import defaultdict
import json,hashlib,statistics
import pyarrow.parquet as pq
ROOT=Path(__file__).resolve().parents[1]
NAMES=['calibrated_service_24h','calibrated_service_24h_step0.5s','calibrated_service_48h']

def main():
    results={}
    for name in NAMES:
        folder=ROOT/'physical_results'/name
        hashes=json.loads((folder/'inputs_sha256.json').read_text())
        errors=[p for p,h in hashes.items() if hashlib.sha256((ROOT/p).read_bytes()).hexdigest()!=h]
        assert not errors,(name,errors)
        summary=json.loads((folder/'summary.json').read_text())
        gates=json.loads((folder/'calibration_acceptance.json').read_text())
        assert all(gates.values()),(name,gates)
        assert summary['final_storage_complete'] and summary['fleet_size']==25
        assert all(not summary['audit'][k] for k in ['occupancy_errors','unprotected_body_samples','motion_bounds_errors'])
        trips=pq.read_table(folder/'trips.parquet').to_pylist();days=defaultdict(list)
        # Scored November 16/17 service days align with these midnight boundaries.
        start=json.loads((ROOT/'configs/l_fleet_plan.json').read_text())['scoring_start_utc_s']
        for row in trips:days[int((row['requested_departure_s']-start)//86400)+1].append(row)
        daily={}
        for day,rows in days.items():
            dep=[max(0,r['departure_s']-r['requested_departure_s']) for r in rows]
            daily[day]=dict(requested=len(rows),completed=sum(r['completed'] for r in rows),
                exact_first_departures=sum(d<=1e-6 for d in dep),
                exact_final_arrivals=sum(r['arrival_delay_s']<=1e-6 for r in rows),
                final_arrivals_within_1s=sum(r['arrival_delay_s']<=1 for r in rows),
                final_arrivals_within_30s=sum(r['arrival_delay_s']<=30 for r in rows),
                max_final_arrival_lateness_s=max(r['arrival_delay_s'] for r in rows),
                mean_final_arrival_lateness_s=statistics.mean(r['arrival_delay_s'] for r in rows))
            assert daily[day]['final_arrivals_within_30s']>=.99*len(rows)
        results[name]=dict(metrics=json.loads((folder/'punctuality.json').read_text()),daily=daily,
            acceptance=gates,input_hash_errors=errors,storage=summary['storage_audit'])
    a=pq.read_table(ROOT/'physical_results'/NAMES[0]/'trips.parquet').to_pylist()
    b={r['instance_id']:r for r in pq.read_table(ROOT/'physical_results'/NAMES[1]/'trips.parquet').to_pylist()}
    comparison=dict(max_first_departure_difference_s=max(abs(r['departure_s']-b[r['instance_id']]['departure_s']) for r in a),
                    max_final_arrival_difference_s=max(abs(r['arrival_s']-b[r['instance_id']]['arrival_s']) for r in a),
                    max_final_lateness_difference_s=max(abs(r['arrival_delay_s']-b[r['instance_id']]['arrival_delay_s']) for r in a))
    assert comparison['max_first_departure_difference_s']==comparison['max_final_lateness_difference_s']==0
    assert comparison['max_final_arrival_difference_s']<=1
    before=json.loads((ROOT/'calibration/before/input_hashes.json').read_text())
    data_changes=[p for p,h in before.items() if p.startswith('data/') and hashlib.sha256((ROOT/p).read_bytes()).hexdigest()!=h]
    assert not data_changes,data_changes
    output=dict(runs=results,half_second_comparison=comparison,source_data_changes=data_changes,
                note='Nominal development calibration and two-day confirmation; not seven-/28-day or real-operation validation.')
    (ROOT/'calibration/validated_results.json').write_text(json.dumps(output,indent=2)+'\n')
    print(json.dumps(output,indent=2))
if __name__=='__main__':main()
