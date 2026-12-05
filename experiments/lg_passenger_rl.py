"""Bounded L-G departure holding with actual physical passenger outcomes.

One controlled connection per run: a one-decision RL pilot, not continuous
network-wide APEX training. All other departures/speeds follow the timetable.
"""
from pathlib import Path
from dataclasses import dataclass,replace,asdict
import sys,json,argparse,math,hashlib
from concurrent.futures import ProcessPoolExecutor
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'mta_stage1/scripts'))
from lg_transfer_demo import LGDemo,passengers
from live_passengers import LiveTransfers,ExternalPassengers
from rail_environment import RailEnvironment
from controller_interface import FollowTimetable

HOLDS=(0,20,40,60,80)

@dataclass(frozen=True)
class TransferObservation:
    values:tuple
    action_mask:tuple=(True,True,True,True,True)
    def vector(self):return self.values


def waiting_rule(obs):
    count,eta,waiting,load,space,gap,rate,late,is_l=obs.values
    # Wait long enough to START boarding; committed boarding finishes safely.
    if count+waiting<=0 or space<=0 or eta>=80:return 0
    action=min(4,max(1,math.floor(max(0,eta)/20)+1))
    served=min(count+waiting,space)
    estimated_delay=max(HOLDS[action],max(0,eta)+served/rate)
    saved_wait=served*max(0,gap-estimated_delay)
    added_aboard_time=load*estimated_delay
    return action if saved_wait>added_aboard_time else 0


def passenger_cost(transfer_seconds,aboard_count,start,end):
    if end<start:raise ValueError('Destination precedes decision')
    return transfer_seconds+aboard_count*(end-start)


class ControlledPassengers(ExternalPassengers):
    def __init__(self):
        super().__init__();self.holds={};self.choose_hold=lambda trip:0
    def _handle(self,event):
        if event.kind=='request':
            trip=event.payload[0]
            if trip not in self.holds:
                hold=self.choose_hold(trip)
                if type(hold) is not int or hold not in HOLDS:raise ValueError('Invalid holding duration')
                self.holds[trip]=self.now+hold
                if hold:
                    self._schedule(self.now+hold,3,'held_request:'+trip,'request',trip)
                    return
        super()._handle(event)


class HoldingBridge(LiveTransfers):
    passenger_engine_class=ControlledPassengers
    def advance(self,time):
        super().advance(time)
        for vehicle,(task,_) in self.sim.engine.pending.items():
            if not task.label.startswith('service:'):continue
            trip=task.label[8:].rsplit(':',1)[0];t=self.engine.trains.get(trip)
            # A hold applies only while doors are open at THIS transfer stop.
            if t and t.opened and not t.closed:
                until=self.engine.holds.get(trip,time)
                if until>task.earliest:
                    task.earliest=until;self.sim.engine.event(until,2,'wake',vehicle,None)


@dataclass(frozen=True)
class Scenario:
    direction:str
    late_walk_s:int
    connecting_count:int
    aboard_count:int
    def __post_init__(self):
        if self.direction not in ('L_to_G','G_to_L'):raise ValueError('Unknown direction')
        if not 1<=self.connecting_count<=100 or not 0<=self.aboard_count<=100:raise ValueError('Invalid count')
        if not -30<=self.late_walk_s<=120:raise ValueError('Invalid walk offset')


def build_environment(case,policy):
    state={}
    def build():
        state['sim']=LGDemo();return state['sim']
    def bridge_factory():
        sim=state['sim'];base=passengers(sim,'walk_180')
        selected=next(i for i in base.incoming if i.group.group_id==case.direction)
        target=selected.group.intended_trip_id
        planned_in=sim.selection['L_inbound' if case.direction=='L_to_G' else 'G_inbound']['arrival_s']
        visit=next(v for v in base.visits if v.trip_id==target)
        walk=visit.departure_s-planned_in-selected.alighting_s+case.late_walk_s
        assert walk>=0
        incoming=[replace(i,group=replace(i.group,count=case.connecting_count,walk_s=walk))
                  if i==selected else i for i in base.incoming]
        visits=[replace(v,initial_occupancy=case.aboard_count) if v.trip_id==target else v for v in base.visits]
        bridge=HoldingBridge(incoming,visits);bridge.decision=None
        def decide(trip):
            if trip!=target:return 0
            e=bridge.engine;t=e.trains[trip];now=e.now
            portions=[p for p in e.portions.values() if p.root_id==case.direction]
            g=e.groups[case.direction]
            approaching=sum(p.count for p in portions if p.state in ('walking','not_started'))
            waiting=sum(p.count for p in portions if p.state=='waiting')
            # Fixed walking duration is an assumed estimate. Before the inbound
            # arrival, use its published time, never its future actual arrival.
            start=g.start_s if case.direction in bridge.started_groups else planned_in+selected.alighting_s
            eta=max(0,start+g.walk_s-now) if approaching else 0
            later=[v.departure_s for v in visits if v.service_id==t.visit.service_id and v.departure_s>t.visit.departure_s]
            obs=TransferObservation((approaching,eta,waiting,t.load,t.visit.capacity-t.load-t.reserved,
                max(0,min(later)-now),t.visit.boarding_rate,max(0,now-t.visit.departure_s),int(t.visit.service_id=='L')))
            action=policy(obs)
            if type(action) is not int or not 0<=action<5:raise ValueError('Invalid action index')
            bridge.decision=dict(trip_id=trip,time_s=now,observation=list(obs.values),action=action,
                hold_s=HOLDS[action],past_transfer_seconds=sum(e.person_seconds.values()),
                destination=g.destination_stop,scheduled_departure_s=t.visit.departure_s)
            return HOLDS[action]
        bridge.engine.choose_hold=decide
        return bridge
    return RailEnvironment(simulator_factory=build,passenger_factory=bridge_factory)


def run(case,policy,out=None):
    env=build_environment(case,policy);env.reset();env.run(FollowTimetable())
    bridge=env.passengers;e=bridge.engine;d=bridge.decision
    assert d is not None
    rows=env.sim.l.stops+env.sim.g.stops
    trip=d['trip_id'];visit=e.trains[trip].visit
    duty=next(x for ds in env.sim.duties.values() for x in ds if x['instance_id']==trip)
    stops=env.sim.times[duty['source_trip_id']]
    leg=next(i for i,s in enumerate(stops) if s['stop_id']==visit.platform_id)
    move=next(m for m in env.sim.engine.moves if m['label']==f'service:{trip}:{leg}')
    end=move['end_s'];departure=move['motion_start_s']
    summary=e.summary()
    assert summary['unfinished_passengers']==0
    assert set(env.sim.engine.positions)==env.sim.engine.completed
    cost=passenger_cost(sum(e.person_seconds.values())-d['past_transfer_seconds'],case.aboard_count,d['time_s'],end)
    scheduled={(duty['instance_id'],s['stop_id']):duty['service_epoch_utc_s']+s['arrival_s']
        for ds in env.sim.duties.values() for duty in ds for s in env.sim.times[duty['source_trip_id']]}
    result=dict(scenario=asdict(case),decision=d,decision_cost_person_seconds=cost,
        transfer_person_seconds=sum(e.person_seconds.values()),
        original_rider_person_seconds=case.aboard_count*(end-d['time_s']),
        target_departure_s=departure,target_destination_s=end,
        target_departure_delay_s=departure-d['scheduled_departure_s'],
        reward=-cost/600,passengers=summary,
        max_station_arrival_delay_s=max(max(0,r['arrival_s']-scheduled[r['instance_id'],r['stop_id']]) for r in rows))
    if out:
        out=Path(out);env.sim.save_results(out);bridge.export(out/'passengers.json')
        (out/'result.json').write_text(json.dumps(result,indent=2))
    return result


def collect_one(job):
    index,case,action=job
    result=run(case,lambda obs:action)
    print(f'Collected case {index}, hold {HOLDS[action]}s',flush=True)
    return result


def evaluate_one(job):
    index,case,name,root=job
    if name=='timetable':policy=lambda obs:0
    elif name=='wait':policy=waiting_rule
    else:
        from apex_dqn import Learner
        learner=Learner.load(root/f'learner_{name.removeprefix("rl_")}.pt',expected_observation_version='transfer_v1')
        policy=lambda obs:learner.act({'t':obs})['t']
    result=run(case,policy,root/f'case_{index}_{name}')
    result.update(case=index,controller=name)
    result['evaluation_source_sha256']=hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
    print(f'Evaluated {index} {name}: hold={result["decision"]["hold_s"]} cost={result["decision_cost_person_seconds"]:.1f}',flush=True)
    return result


def main():
    p=argparse.ArgumentParser();p.add_argument('--output-dir',type=Path,required=True)
    p.add_argument('--collect-only',action='store_true');p.add_argument('--data',type=Path)
    a=p.parse_args();a.output_dir.mkdir(parents=True,exist_ok=False)
    train=[Scenario(d,eta,n,load) for d in ('L_to_G','G_to_L')
           for eta,n,load in [(10,2,10),(30,8,10),(50,2,90),(70,8,90),(30,2,90),(50,8,10),(30,8,100),(-10,8,10),(110,4,20)]]
    tests=[Scenario(d,eta,n,load) for d in ('L_to_G','G_to_L')
           for eta,n,load in [(25,6,15),(55,1,90),(45,7,100),(100,4,20)]]
    sources=[Path(__file__),ROOT/'mta_stage1/scripts/apex_dqn.py']
    (a.output_dir/'design.json').write_text(json.dumps(dict(training=[asdict(c) for c in train],testing=[asdict(c) for c in tests],
        hold_seconds=HOLDS,seeds=[7,17,27],updates=3000,
        scope='One departure decision per physical run; offline DQN using complete sampled outcomes; other trains follow timetable',
        reward='Negative remaining transfer time plus original riders time through next station, divided by 600',
        source_data_path=str(a.data) if a.data else None,
        source_data_sha256=hashlib.sha256(a.data.read_bytes()).hexdigest() if a.data else None,
        sha256={str(f.relative_to(ROOT)):hashlib.sha256(f.read_bytes()).hexdigest() for f in sources}),indent=2))
    training=json.loads(a.data.read_text()) if a.data else []
    key=lambda case,action:(json.dumps(case,sort_keys=True),action)
    expected={key(asdict(c),act) for c in train for act in range(5)}
    existing=[key(r['scenario'],r['decision']['action']) for r in training]
    if len(set(existing))!=len(existing) or not set(existing)<=expected:
        raise ValueError('Duplicate or unexpected source training case/action')
    jobs=[(i,c,act) for i,c in enumerate(train) for act in range(5) if key(asdict(c),act) not in existing]
    if jobs:
        with ProcessPoolExecutor(max_workers=2) as pool:
            for result in pool.map(collect_one,jobs):
                training.append(result)
                (a.output_dir/'training_progress.json').write_text(json.dumps(training,indent=2))
    order={key(asdict(c),act):i*5+act for i,c in enumerate(train) for act in range(5)}
    training.sort(key=lambda r:order[key(r['scenario'],r['decision']['action'])])
    assert len(training)==len(expected)
    (a.output_dir/'training.json').write_text(json.dumps(training,indent=2))
    if a.collect_only:return
    from apex_dqn import Learner,Config
    for seed in (7,17,27):
        learner=Learner(Config(seed=seed,observation_version='transfer_v1',warmup=32))
        for i,r in enumerate(training):
            learner.add(dict(trip_id=str(i),observation=TransferObservation(tuple(r['decision']['observation'])),
                action=r['decision']['action'],reward=r['reward'],elapsed_s=20,terminated=True,truncated=False,next_observation=None))
        for _ in range(3000):learner.train()
        learner.save(a.output_dir/f'learner_{seed}.pt')
    results=[]
    jobs=[(index,case,name,a.output_dir) for index,case in enumerate(tests)
          for name in ('timetable','wait','rl_7','rl_17','rl_27')]
    with ProcessPoolExecutor(max_workers=2) as pool:
        for r in pool.map(evaluate_one,jobs):
            results.append(r)
            (a.output_dir/'evaluation.json').write_text(json.dumps(results,indent=2))

if __name__=='__main__':main()
