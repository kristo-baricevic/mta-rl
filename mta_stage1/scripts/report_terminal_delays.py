"""Locate delay growth for every scored trip, without claiming a causal split.

An increase at a stop may include earlier congestion, movement time, or waiting.
The separate protection wait is measured by the engine; it must not be added to
the increase again. Blocking snapshots provide examples, not exhaustive durations.
"""
import json
from collections import defaultdict
import pyarrow.parquet as pq
from run_physical_baseline import ROOT
from summarize_punctuality import summarize
from integrate_supplement import save

def ledger(folder):
    read=lambda name:pq.read_table(folder/f'{name}.parquet').to_pylist()
    duties={r['instance_id']:r for r in pq.read_table(ROOT/'data/l_november_duties.parquet').to_pylist()}
    schedules=defaultdict(list)
    for row in pq.read_table(ROOT/'data/stop_times.parquet').to_pylist():
        schedules[row['trip_id']].append(row)
    for rows in schedules.values():rows.sort(key=lambda r:r['stop_sequence'])
    stops=defaultdict(list)
    for row in read('stops'):stops[row['instance_id']].append(row)
    waits={r['label']:r for r in read('protection_waits')}
    trips=[];legs=[]
    for trip in read('trips'):
        iid=trip['instance_id'];d=duties[iid];schedule=schedules[d['source_trip_id']]
        observed=stops[iid];assert len(observed)==len(schedule)-1
        previous=0.;increases=recovery=0.;largest=None
        for i,stop in enumerate(observed):
            assert stop['stop_id']==schedule[i+1]['stop_id']
            expected=d['service_epoch_utc_s']+schedule[i+1]['arrival_s']
            delay=max(0,stop['arrival_s']-expected)
            increase=max(0,delay-previous);recovered=max(0,previous-delay)
            wait=waits[f'service:{iid}:{i}']
            departure_delay=stop['leg_departure_s']-stop['scheduled_departure_s']
            ready_delay=max(0,wait['requested_s']-stop['scheduled_departure_s'])
            assert abs(departure_delay-ready_delay-wait['wait_s'])<1e-5
            row=dict(instance_id=iid,vehicle_id=trip['vehicle_id'],leg=i,
                arrival_stop=stop['stop_id'],arrival_delay_s=delay,
                delay_increase_s=increase,delay_recovered_s=recovered,
                departure_delay_s=departure_delay,ready_delay_s=ready_delay,
                protection_wait_before_motion_s=wait['wait_s'])
            legs.append(row);increases+=increase;recovery+=recovered;previous=delay
            if largest is None or increase>largest['delay_increase_s']:largest=row
        assert abs(increases-recovery-trip['arrival_delay_s'])<1e-5
        trips.append(dict(instance_id=iid,vehicle_id=trip['vehicle_id'],
            final_delay_s=trip['arrival_delay_s'],total_delay_gained_s=increases,
            total_delay_recovered_s=recovery,
            largest_delay_increase_stop=largest['arrival_stop'],
            largest_delay_increase_s=largest['delay_increase_s']))
    return trips,legs

if __name__=='__main__':
    out=ROOT/'terminal_investigation';comparisons={}
    for profile in ['base_10mph','comparison_15mph']:
        folder=ROOT/'physical_results'/f'{profile}_24h'
        trips,legs=ledger(folder)
        save(out,profile+'_trip_delays',trips,True)
        save(out,profile+'_stop_delays',legs)
        comparisons[profile]=dict(before=summarize(out/'before'/folder.name),after=summarize(folder))
    (out/'comparison.json').write_text(json.dumps(comparisons,indent=2)+'\n')
    print(json.dumps(comparisons,indent=2))
