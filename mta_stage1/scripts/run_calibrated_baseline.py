"""Run a calibration candidate and immediately save per-trip diagnostics."""
from pathlib import Path
import argparse,json,statistics
from collections import defaultdict
import pyarrow.parquet as pq
from run_physical_baseline import LBaseline,ROOT
from summarize_punctuality import summarize
from terminal_demonstration import observe

def run(profile,hours=24,step=1.):
    sim=LBaseline(profile,hours,step)
    assert sim.calibration and sim.calibration['train_length_m']==sim.engine.p.length
    labels=set()
    for ds in sim.duties.values():
        for d in ds:
            labels.add(f"service:{d['instance_id']}:0")
            if d['destination'] in ['L01','L29']:labels.add(f"service:{d['instance_id']}:{len(sim.times[d['source_trip_id']])-2}")
    trace=observe(sim.engine,labels,sim.start,sim.end+7200)
    summary=sim.run()
    suffix='' if step==1 else f'_step{step:g}s'
    folder=ROOT/'physical_results'/f'{profile}_{hours}h{suffix}'
    metrics=summarize(folder);trips=pq.read_table(folder/'trips.parquet').to_pylist()
    metrics['arrivals_within_one_second']=sum(r['completed'] and r['arrival_delay_s']<=1 for r in trips)
    dep=[max(0,r['departure_s']-r['requested_departure_s']) for r in trips if r['departure_s'] is not None]
    metrics['departures_within_30_seconds']=sum(d<=30 for d in dep)
    metrics['departures_within_one_second']=sum(d<=1 for d in dep)
    by_id={d['instance_id']:d for d in sim.all_requested};stops=defaultdict(list)
    for s in sim.stops:
        if s['instance_id'] in by_id:stops[s['instance_id']].append(s)
    legs=[]
    waits={(r['vehicle_id'],r['label']):r for r in sim.engine.waits}
    for iid,rows in stops.items():
        d=by_id[iid];scheduled=sim.times[d['source_trip_id']];epoch=d['service_epoch_utc_s']
        for i,s in enumerate(rows):
            label=f'service:{iid}:{i}';w=waits.get((d['vehicle_id'],label),{})
            a=epoch+scheduled[i+1]['arrival_s'];dep_s=epoch+scheduled[i]['departure_s']
            legs.append(dict(instance_id=iid,vehicle_id=d['vehicle_id'],leg=i,from_stop=scheduled[i]['stop_id'],to_stop=s['stop_id'],
                scheduled_departure_s=dep_s,actual_departure_s=s['leg_departure_s'],scheduled_arrival_s=a,actual_arrival_s=s['arrival_s'],
                arrival_lateness_s=max(0,s['arrival_s']-a),departure_lateness_s=max(0,s['leg_departure_s']-dep_s),
                eligible_lateness_s=w.get('requested_s',s['leg_departure_s'])-dep_s,
                dispatch_wait_s=w.get('wait_s',0),travel_minus_allowance_s=s['arrival_s']-s['leg_departure_s']-(a-dep_s)))
    metrics['scored_legs']=len(legs)
    metrics['stop_arrivals_within_30_seconds']=sum(r['arrival_lateness_s']<=30 for r in legs)
    metrics['stop_departures_within_30_seconds']=sum(r['departure_lateness_s']<=30 for r in legs)
    metrics['max_stop_arrival_lateness_s']=max(r['arrival_lateness_s'] for r in legs)
    metrics['max_stop_departure_lateness_s']=max(r['departure_lateness_s'] for r in legs)
    late=[]
    for t in trips:
        if t['completed'] and (t['arrival_delay_s']>1e-6 or t['departure_s']>t['requested_departure_s']+1e-6 or any(r['instance_id']==t['instance_id'] and max(r['arrival_lateness_s'],r['departure_lateness_s'])>30 for r in legs)):
            ls=[r for r in legs if r['instance_id']==t['instance_id']]
            previous=[m for m in sim.engine.moves if m['vehicle_id']==t['vehicle_id'] and m['start_s']<t['departure_s']][-5:]
            late.append(dict(trip=t,first_late_leg=next((r for r in ls if max(r['arrival_lateness_s'],r['departure_lateness_s'])>1e-6),None),
                preceding_movements=previous,late_legs=[r for r in ls if max(r['arrival_lateness_s'],r['departure_lateness_s'])>1e-6]))
    before=ROOT/'physical_results/base_10mph_24h'
    old={r['instance_id']:r for r in pq.read_table(before/'trips.parquet').to_pylist()}
    oldstops={(r['instance_id'],r['stop_id']):r for r in pq.read_table(before/'stops.parquet').to_pylist()}
    worse=[]
    for t in trips:
        o=old.get(t['instance_id'])
        if o and t['completed'] and (t['arrival_delay_s']>o['arrival_delay_s']+1e-6 or t['departure_s']>o['departure_s']+1e-6):
            first=next((dict(after=s,before=oldstops[(t['instance_id'],s['stop_id'])]) for s in stops[t['instance_id']]
                if abs(s['arrival_s']-oldstops[(t['instance_id'],s['stop_id'])]['arrival_s'])>1e-6 or abs(s['leg_departure_s']-oldstops[(t['instance_id'],s['stop_id'])]['leg_departure_s'])>1e-6),None)
            worse.append(dict(instance_id=t['instance_id'],arrival_change_s=t['arrival_delay_s']-o['arrival_delay_s'],departure_change_s=t['departure_s']-o['departure_s'],first_divergence=first))
    acceptance=dict(all_trips_complete=summary['all_requested_trips_completed'],same_25_trains=summary['fleet_size']==25,
        arrivals_99pct_within_30s=metrics['within_30_seconds']>=.99*len(trips),departures_99pct_within_30s=metrics['departures_within_30_seconds']>=.99*len(trips),
        worst_arrival_under_60s=metrics['max_delay_s']<=60,worst_departure_under_60s=metrics['max_departure_delay_s']<=60,
        no_active_terminal_wait_over_30min=summary['storage_audit']['active_terminal_waits_over_30_minutes']==0)
    for name,value in [('punctuality.json',metrics),('late_trip_causes.json',late),('worsened_trips.json',worse),('terminal_blocking_trace.json',trace),('calibration_acceptance.json',acceptance)]:
        (folder/name).write_text(json.dumps(value,indent=2)+'\n')
    import pyarrow as pa
    pq.write_table(pa.Table.from_pylist(legs),folder/'scored_leg_diagnostics.parquet')
    print(json.dumps(dict(profile=profile,metrics=metrics,acceptance=acceptance,worsened_trips=len(worse)),indent=2),flush=True)

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--profile',default='calibrated_service');p.add_argument('--hours',type=int,default=24);p.add_argument('--step-s',type=float,default=1.)
    args=p.parse_args();run(args.profile,args.hours,args.step_s)
