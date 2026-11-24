"""Compare only station-to-station pacing; never alter frozen simulator files."""
from pathlib import Path
import sys,json,hashlib,argparse,copy
from collections import Counter,defaultdict
import pyarrow as pa
import pyarrow.parquet as pq
REPO=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(REPO/'mta_stage1/scripts'))
from run_physical_baseline import LBaseline,ROOT
from summarize_punctuality import summarize
from terminal_demonstration import observe

class Comparison(LBaseline):
    def __init__(self,mode):
        super().__init__('calibrated_service')
        assert mode in ['timetable','maximum_speed']
        self.mode=mode;self.profile='controller_comparison_'+mode
        self.decisions=[];self.speeds=[]
        original=self.engine.rolling.start
        def start(vehicle,task,age,route):
            original(vehicle,task,age,route)
            state=self.engine.rolling.states[vehicle]
            if task.label.startswith('service:'):
                self.speeds.append(dict(vehicle_id=vehicle,label=task.label,chosen_cap_m_s=state['cap'],track_cap_m_s=route.segments[0]['speed_cap_m_s']))
        self.engine.rolling.start=start
    def program(self,vehicle):
        original=super().program(vehicle);value=None
        while True:
            try:task=original.send(value)
            except StopIteration:return
            if task.label.startswith('service:'):
                original_pacing=task.pace_to_target
                if self.mode=='maximum_speed':task.pace_to_target=False
                self.decisions.append(dict(vehicle_id=vehicle,label=task.label,original_pacing=original_pacing,pace_to_target=task.pace_to_target,earliest_s=task.earliest,target_s=task.target))
            value=yield task

def run(mode):
    folder=ROOT/'physical_results'/('controller_comparison_'+mode+'_24h')
    assert not folder.exists(),f'Refusing to overwrite {folder}'
    sim=Comparison(mode)
    trace=observe(sim.engine,start=sim.start,end=sim.cutoff)
    summary=sim.run()
    requested={d['instance_id'] for d in sim.all_requested}
    def scored(label):return label.startswith('service:') and label[len('service:'):].rsplit(':',1)[0] in requested
    speeds=[r for r in sim.speeds if scored(r['label'])]
    decisions=[r for r in sim.decisions if scored(r['label'])]
    bytrip=defaultdict(list)
    for s in sim.stops:
        if s['instance_id'] in requested:bytrip[s['instance_id']].append(s)
    legs=[];waits={(r['vehicle_id'],r['label']):r for r in sim.engine.waits}
    duties={d['instance_id']:d for d in sim.all_requested}
    for iid,stops in bytrip.items():
        d=duties[iid];scheduled=sim.times[d['source_trip_id']];epoch=d['service_epoch_utc_s']
        for i,s in enumerate(stops):
            label=f'service:{iid}:{i}';w=waits.get((d['vehicle_id'],label),{})
            legs.append(dict(instance_id=iid,vehicle_id=d['vehicle_id'],leg=i,from_stop=scheduled[i]['stop_id'],to_stop=s['stop_id'],
                departure_s=s['leg_departure_s'],arrival_s=s['arrival_s'],scheduled_arrival_s=epoch+scheduled[i+1]['arrival_s'],scheduled_departure_s=epoch+scheduled[i]['departure_s'],
                arrival_lateness_s=max(0,s['arrival_s']-epoch-scheduled[i+1]['arrival_s']),departure_lateness_s=max(0,s['leg_departure_s']-epoch-scheduled[i]['departure_s']),
                moving_s=s['arrival_s']-s['leg_departure_s'],station_wait_before_s=None if i==0 else s['leg_departure_s']-stops[i-1]['arrival_s'],dispatch_wait_s=w.get('wait_s',0)))
    metrics=summarize(folder)
    metrics.update(scored_legs=len(legs),moving_hours=sum(r['moving_s'] for r in legs)/3600,
        intermediate_station_wait_hours=sum(r['station_wait_before_s'] or 0 for r in legs)/3600,
        stop_arrivals_within_30s=sum(r['arrival_lateness_s']<=30 for r in legs),stop_departures_within_30s=sum(r['departure_lateness_s']<=30 for r in legs),
        max_stop_arrival_lateness_s=max(r['arrival_lateness_s'] for r in legs),max_stop_departure_lateness_s=max(r['departure_lateness_s'] for r in legs),
        rolling_speed_cap_counts=dict(Counter(r['chosen_cap_m_s'] for r in speeds)))
    for name,value in [('comparison_metrics.json',metrics),('speed_decisions.json',speeds),('pacing_decisions.json',decisions),('terminal_blocking_trace.json',trace)]:
        (folder/name).write_text(json.dumps(value,indent=2)+'\n')
    pq.write_table(pa.Table.from_pylist(legs),folder/'comparison_legs.parquet')
    source=Path(__file__)
    (folder/'experiment.json').write_text(json.dumps(dict(mode=mode,source_profile='calibrated_service',script_sha256=hashlib.sha256(source.read_bytes()).hexdigest(),
        single_change='maximum_speed sets pace_to_target=False for passenger service tasks; departure constraints, target-based route ordering, terminal dispatch and all physical settings retained',
        initialization='Identical physical initial positions and scheduled duties; each controller runs its own Sunday warmup before scored Monday.'),indent=2)+'\n')
    if mode=='timetable':
        frozen=ROOT/'physical_results/calibrated_service_24h'
        for name in ['trips','stops','movements','protection_waits']:
            assert pq.read_table(folder/(name+'.parquet')).to_pylist()==pq.read_table(frozen/(name+'.parquet')).to_pylist(),name
        (folder/'frozen_reproduction.json').write_text(json.dumps(dict(exact_match=['trips','stops','movements','protection_waits']))+'\n')
    print(json.dumps(dict(mode=mode,metrics=metrics,audit=summary['audit']),indent=2),flush=True)

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('mode',choices=['timetable','maximum_speed']);run(p.parse_args().mode)
