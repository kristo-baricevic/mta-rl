"""Real L timetable plus a simplified, physical G corridor and live transfers."""
from pathlib import Path
from collections import defaultdict
from dataclasses import replace
import sys,json,time,argparse,statistics,multiprocessing,hashlib
from concurrent.futures import ProcessPoolExecutor
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'mta_stage1/scripts'))
from run_physical_baseline import LBaseline
from g_timetable_demo import load_g_inputs,GService
from rail_environment import RailEnvironment
from controller_interface import FollowTimetable
from passengers import PassengerGroup,TrainVisit
from live_passengers import LiveTransfers,IncomingTransfer
from integrate_supplement import save

CASES=('no_passengers','walk_180','walk_270','walk_360','late_g','full_g','full_l','slow_boarding')


class LGDemo:
    def __init__(self,hours=2):
        self.l=LBaseline('calibrated_service',hours)
        self.engine=self.l.engine;self.start=self.l.start;self.end=self.l.end;self.cutoff=self.l.cutoff
        self.g=GService(self.engine,load_g_inputs(self.start,self.end))
        self.times=dict(self.l.times);self.duties=dict(self.l.duties)
        for t in self.g.inputs['trips']:
            self.times[t['source_trip_id']]=[dict(stop_id=s['stop_id'],arrival_s=s['arrival_s']-t['service_epoch_utc_s'],
                departure_s=s['departure_s']-t['service_epoch_utc_s']) for s in t['stops']]
            self.duties[t['vehicle_id']]=[dict(instance_id=t['instance_id'],source_trip_id=t['source_trip_id'],service_epoch_utc_s=t['service_epoch_utc_s'])]

    def initialize(self):
        if getattr(self,'passenger_bridge',None):
            self.l.passenger_bridge=self.passenger_bridge;self.g.bridge=self.passenger_bridge
        self.l.initialize();self.g.initialize()

    def save_results(self,out):
        out=Path(out);out.mkdir(parents=True,exist_ok=False)
        audit=self.engine.audit();audit.update(self.engine.check_body_coverage(5));audit.update(self.engine.rolling.report())
        assert not audit['occupancy_errors'] and not audit['unprotected_body_samples'] and not audit['motion_bounds_errors']
        assert set(self.engine.positions)==set(self.engine.initial_positions)==self.engine.completed
        records=[];summaries={}
        scheduled={(d['instance_id'],r['stop_id']):d['service_epoch_utc_s']+r['arrival_s']
            for duties in self.duties.values() for d in duties for r in self.times[d['source_trip_id']]}
        all_stops=self.l.stops+self.g.stops
        for service,wanted,source in [('L',[d['instance_id'] for d in self.l.all_requested],self.l.records),
                                      ('G',[t['instance_id'] for t in self.g.inputs['trips']],self.g.records)]:
            rows=[dict(source[k],service=service) for k in wanted]
            for row in rows:
                row['completed']=row['arrival_s'] is not None and row['arrival_s']<=self.cutoff
                row['arrival_delay_s']=max(0,row['arrival_s']-row['requested_arrival_s']) if row['completed'] else None
            done=[r for r in rows if r['completed']];assert len(done)==len(rows)
            ids=set(wanted);observed=[s for s in all_stops if s['instance_id'] in ids]
            summaries[service]=dict(requested=len(rows),completed=len(done),
                mean_final_delay_s=statistics.mean(r['arrival_delay_s'] for r in done),
                max_final_delay_s=max(r['arrival_delay_s'] for r in done),
                max_station_arrival_delay_s=max(max(0,s['arrival_s']-scheduled[(s['instance_id'],s['stop_id'])]) for s in observed),
                max_station_departure_delay_s=max(s['leg_departure_s']-s['scheduled_departure_s'] for s in observed))
            records.extend(rows)
        stops=all_stops
        assert all(s['leg_departure_s']>=s['scheduled_departure_s']-1e-6 for s in stops)
        summary=dict(services=summaries,physical_trains=len(self.engine.positions),fixed_fleet_preserved=True,
            all_programs_finished=True,audit=audit,scope='Two-hour departures; complete G routes; simplified G tracks and staging; L operating model unchanged')
        save(out,'trips',records);save(out,'stops',stops);save(out,'movements',self.engine.moves)
        (out/'summary.json').write_text(json.dumps(summary,indent=2))
        (out/'g_inputs.json').write_text(json.dumps(self.g.inputs,indent=2))
        (out/'initial_positions.json').write_text(json.dumps(self.engine.initial_positions,indent=2))
        (out/'final_positions.json').write_text(json.dumps(self.engine.positions,indent=2))
        return summary


def l_calls(sim,stop):
    result=[]
    for duties in sim.l.duties.values():
        for d in duties:
            rows=sim.l.times[d['source_trip_id']];epoch=d['service_epoch_utc_s']
            for i,s in enumerate(rows[1:-1],1):
                departure=epoch+s['departure_s']
                if s['stop_id']==stop and sim.start<=departure<sim.end+1800:
                    result.append(dict(trip_id=d['instance_id'],arrival_s=epoch+s['arrival_s'],departure_s=departure,
                        destination=rows[i+1]['stop_id']))
    return sorted(result,key=lambda r:(r['departure_s'],r['trip_id']))


def passengers(sim,case):
    if case not in CASES or case=='no_passengers':raise ValueError('Unknown passenger scenario')
    if sim.engine.programs:raise RuntimeError('Configure passengers before train initialization')
    south=sorted([dict(trip_id=t['instance_id'],**next(s for s in t['stops'] if s['stop_id']=='G29S'))
                  for t in sim.g.inputs['trips'] if t['direction']=='S'],key=lambda r:r['departure_s'])
    north=sorted([dict(trip_id=t['instance_id'],**next(s for s in t['stops'] if s['stop_id']=='G29N'))
                  for t in sim.g.inputs['trips'] if t['direction']=='N'],key=lambda r:r['arrival_s'])
    pairs=[]
    for incoming in l_calls(sim,'L10S'):
        if not sim.start+300<=incoming['arrival_s']<sim.start+3600:continue
        eligible=[(i,g) for i,g in enumerate(south) if g['departure_s']>=incoming['arrival_s']+185]
        if eligible:
            i,g=eligible[0]
            if len(south)-i>=4:pairs.append((abs(g['departure_s']-incoming['arrival_s']-5-270),incoming['trip_id'],incoming,g,i))
    if not pairs:raise ValueError('Insufficient G connections in this demonstration window')
    _,_,lin,gout,index=min(pairs,key=lambda r:r[:2])
    gin=next(r for r in north if r['arrival_s']>=sim.start);lvisits=l_calls(sim,'L10N')
    lout=next(r for r in lvisits if r['departure_s']>=gin['arrival_s']+185)
    walk=int(case.removeprefix('walk_')) if case.startswith('walk_') else 180
    incoming=[IncomingTransfer(lin['trip_id'],'L10S',PassengerGroup('L_to_G',8,0,walk,'G29S','G',gout['trip_id'],'G30S'),5),
        IncomingTransfer(gin['trip_id'],'G29N',PassengerGroup('G_to_L',6,0,walk,'L10N','L',lout['trip_id'],lout['destination']),5)]
    visits=[]
    for i,g in enumerate(south):
        load=100 if case=='full_g' and i in [index,index+1] else 97 if case=='full_g' and i==index+2 else 0
        rate=.1 if case=='slow_boarding' and g['trip_id']==gout['trip_id'] else 1.
        visits.append(TrainVisit(g['trip_id'],'G','G29S',0,g['departure_s'],100,initial_occupancy=load,
            boarding_rate=rate,stops=('G30S',)))
    for r in lvisits:
        visits.append(TrainVisit(r['trip_id'],'L','L10N',0,r['departure_s'],100,
            initial_occupancy=100 if case=='full_l' and r['trip_id']==lout['trip_id'] else 0,stops=(r['destination'],)))
    sim.g.delays={(gin['trip_id'],'G30N'):1500} if case=='late_g' else {}
    sim.selection=dict(L_inbound=lin,G_outbound=gout,G_inbound=gin,L_outbound=lout,
        walking_s=walk,inbound_alighting_s=5,tracked_passengers=14,
        receiving_capacity='100 synthetic places per train; background loads are test inputs, not actual capacities',
        injected_G_Broadway_departure_delay_s=1500 if case=='late_g' else 0,
        slow_boarding_rate=.1 if case=='slow_boarding' else None)
    return LiveTransfers(incoming,visits)


def environment(case):
    if case not in CASES:raise ValueError('Unknown L–G scenario')
    state={}
    def build():
        state['sim']=LGDemo();return state['sim']
    return RailEnvironment(simulator_factory=build,
        passenger_factory=None if case=='no_passengers' else lambda:passengers(state['sim'],case))


def check_passengers(env,case):
    bridge=env.passengers;engine=bridge.engine;summary=engine.summary()
    assert summary['requested_passengers']==summary['accounted_passengers']==summary['completed_passengers']==14
    groups={i.group.group_id:i for i in bridge.incoming};arrivals={r['group_id']:r['time_s'] for r in bridge.links if r['event']=='physical_inbound_arrival'}
    for p in engine.portions.values():
        item=groups[p.root_id];visit=engine.trains[p.boarded_trip].visit
        assert abs(p.walk_completed_s-(arrivals[p.root_id]+5+item.group.walk_s))<1e-6
        assert p.board_started_s>=p.walk_completed_s
        assert abs(p.board_completed_s-p.board_started_s-p.count/visit.boarding_rate)<1e-5
        assert p.departed_s>=p.board_completed_s
        stops=env.sim.times[next(d['source_trip_id'] for ds in env.sim.duties.values() for d in ds if d['instance_id']==p.boarded_trip)]
        leg=next(i for i,s in enumerate(stops) if s['stop_id']==visit.platform_id)
        move=next(m for m in env.sim.engine.moves if m['label']==f'service:{p.boarded_trip}:{leg}')
        assert p.departed_s==move['motion_start_s']
        event=next(r for r in bridge.links if r['event']=='physical_destination_arrival' and r['portion_id']==p.portion_id)
        assert event['time_s']==move['end_s'] and p.completed_s>=event['time_s']+p.count/visit.alighting_rate
    if case=='full_g':
        portions=[p for p in engine.portions.values() if p.root_id=='L_to_G']
        assert sorted(p.count for p in portions)==[3,5]
        assert all(p.connection_outcome=='miss' and p.miss_reason=='capacity' for p in portions)
        assert sum(r['count'] for r in engine.timeline if r['event']=='left_behind' and r.get('root_id')=='L_to_G')>=16
    if case in ('late_g','full_l'):
        assert all(p.connection_outcome=='miss' for p in engine.portions.values() if p.root_id=='G_to_L')
    if case=='slow_boarding':
        p=next(p for p in engine.portions.values() if p.root_id=='L_to_G')
        assert p.departed_s>engine.trains[p.boarded_trip].visit.departure_s
    return dict(all_passed=True,actual_train_timestamps=True,walking_and_boarding_arithmetic=True,
        all_passengers_retained=True,summary=summary)


def run_case(args):
    case,root=args;out=root/case
    if out.exists():raise FileExistsError(out)
    env=environment(case);env.reset();controller=FollowTimetable();last=time.monotonic();checkpoints=[];next_check=env.sim.start
    while not env.done:
        env.step(controller.act(env.decisions()))
        if env.passengers and env.sim.engine.now>=next_check:
            checkpoints.append(env.passengers.engine.summary());next_check+=60
        if time.monotonic()-last>30:
            print(json.dumps(dict(case=case,hour=(env.sim.engine.now-env.sim.start)/3600)),flush=True);last=time.monotonic()
    summary=env.sim.save_results(out)
    if env.passengers:
        checks=check_passengers(env,case);env.passengers.export(out/'passengers.json')
        assert all(s['accounted_passengers']==14 for s in checkpoints)
        (out/'checks.json').write_text(json.dumps(checks,indent=2))
        (out/'passenger_checkpoints.json').write_text(json.dumps(checkpoints,indent=2))
        (out/'selection_and_assumptions.json').write_text(json.dumps(env.sim.selection,indent=2))
        summary['passengers']=checks['summary']
    (out/'result.json').write_text(json.dumps(summary,indent=2));print(json.dumps(dict(case=case,services=summary['services'],passengers=summary.get('passengers'))),flush=True)
    return summary


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--output-dir',type=Path,required=True)
    p.add_argument('--cases',nargs='+',choices=CASES,default=list(CASES));p.add_argument('--processes',type=int,default=2)
    a=p.parse_args();a.output_dir.mkdir(parents=True,exist_ok=False)
    files=[Path(__file__)]+list((ROOT/'mta_stage1/scripts').glob('*.py'))
    (a.output_dir/'design.json').write_text(json.dumps(dict(cases=a.cases,controller='FollowTimetable',
        L_departure_hours=2,G_departure_hours=2,finish_hours=2,
        code_sha256={str(f.relative_to(ROOT)):hashlib.sha256(f.read_bytes()).hexdigest() for f in files}),indent=2))
    with ProcessPoolExecutor(max_workers=a.processes,mp_context=multiprocessing.get_context('spawn')) as pool:
        results=list(pool.map(run_case,[(case,a.output_dir) for case in a.cases]))
    (a.output_dir/'results.json').write_text(json.dumps(dict(zip(a.cases,results)),indent=2))
