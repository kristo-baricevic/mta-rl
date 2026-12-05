"""Train actions and full journeys share one physical clock."""
import sys
from pathlib import Path
import pytest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from physical_core import Engine,Protection,Task
from journey_passengers import Journey,Leg,JourneyPassengers
from planned_environment import PlannedEnvironment


class TransferRailway:
    def __init__(self):
        self.engine=Engine(Protection({'L':5000,'G':5000},{}),0,rolling_parts={'L','G'})
        self.cutoff=500;self.end=400;self.records={};self.stops=[]
        self.duties={s:[dict(instance_id=s,source_trip_id=s,service_epoch_utc_s=0)] for s in ('L','G')}
        self.times={s:[dict(stop_id=s+str(i),arrival_s=start+100*i,departure_s=start+100*i) for i in range(3)] for s,start in [('L',0),('G',100)]}
    def initialize(self):
        def program(service):
            self.records[service]=dict(vehicle_id=service,arrival_s=None)
            for i in range(2):
                row=self.times[service][i];earliest=max(self.engine.now+2,row['departure_s'])
                self.passenger_bridge.stop(service,row['stop_id'],self.engine.now,earliest)
                yield Task(f'service:{service}:{i}',[[dict(segments=[dict(part_id=service,from_m=500+1000*i,to_m=1500+1000*i,length_m=1000,speed_cap_m_s=20)])]],earliest)
                self.stops.append(dict(instance_id=service,stop_id=service+str(i+1),arrival_s=self.engine.now))
                self.passenger_bridge.arrive(service,service+str(i+1),self.engine.now)
            self.records[service]['arrival_s']=self.engine.now
            if getattr(self,'store',False):
                yield Task('storage',[[dict(segments=[dict(part_id=service,from_m=2500,to_m=3500,length_m=1000,speed_cap_m_s=20)])]],self.engine.now+2)
        for s in ('L','G'):self.engine.add(s,program(s),s,500)


def passenger_factory(sim,walk=20):
    return JourneyPassengers([
        Journey('transfer',2,0,(Leg('L','L0','L1','L'),Leg('G','G1','G2','G')),(walk,),(20,)),
        Journey('aboard',3,0,(Leg('G','G0','G2','G'),))],
        {'L':'L','G':'G'},capacity=10,boarding_rate=1,alighting_rate=1)


def test_same_actions_same_physics_different_shared_reward_only():
    envs=[PlannedEnvironment(TransferRailway,passenger_factory,reward_mode=mode) for mode in ('stop','transfer')]
    totals=[]
    for env in envs:
        env.reset();rewards=0
        while not env.done:
            observations=env.observe()
            result=env.step({v:2 if o.active else 0 for v,o in observations.items()})
            assert result.rewards['L']==result.rewards['G']
            rewards+=sum(result.rewards.values())
        totals.append(rewards)
        stats=env.motion.passengers.summary()
        assert stats['completed_passengers']==5
        assert stats['successful_connections']==2
        assert stats['person_seconds']>0
    assert envs[0].sim.stops==envs[1].sim.stops
    assert totals[0]==4
    assert totals[1]==pytest.approx(6-.1*stats['person_seconds']/60)


def test_hidden_walk_draw_does_not_enter_model_or_mask():
    envs=[PlannedEnvironment(TransferRailway,lambda sim,w=w:passenger_factory(sim,w),reward_mode='transfer') for w in (100,200)]
    for env in envs:
        env.reset()
        while env.sim.engine.now<120:
            env.step({v:2 if o.active else 0 for v,o in env.observe().items()})
    assert envs[0].observe()==envs[1].observe()


def test_checkpoint_covers_passengers_waiting_and_onboard(tmp_path):
    from training_restart import Session
    from apex_dqn import Learner,Config
    def factory():
        env=PlannedEnvironment(TransferRailway,passenger_factory,reward_mode='transfer');env.reset();return env
    session=Session(factory(),Learner(Config.planned()),'journey-contract')
    for _ in range(5):session.step({v:2 if o.active else 0 for v,o in session.env.observe().items()})
    session.save(tmp_path/'checkpoint')
    restored=Session.restore(tmp_path/'checkpoint',factory,'journey-contract')
    assert session.state_digest()==restored.state_digest()
    while not session.env.done:
        actions={v:2 if o.active else 0 for v,o in session.env.observe().items()}
        assert session.step(actions)==restored.step(actions)


@pytest.mark.parametrize('connecting,aboard,waiting_is_better',[(1,100,False),(100,1,True)])
def test_plan_reward_holding_tradeoff_counts_all_riders(connecting,aboard,waiting_is_better):
    def people(sim):
        return JourneyPassengers([
            Journey('transfer',connecting,0,(Leg('L','L0','L1','L'),Leg('G','G1','G2','G')),(135,),(135,)),
            Journey('aboard',aboard,0,(Leg('G','G0','G2','G'),))],
            {'L':'L','G':'G'},capacity=101,boarding_rate=100,alighting_rate=100)
    scores=[];completed=[]
    for hold in (False,True):
        env=PlannedEnvironment(TransferRailway,people,reward_mode='transfer');env.reset();score=0
        while not env.done:
            actions={v:2 if o.active else 0 for v,o in env.observe().items()}
            if env.sim.engine.now==200:
                from planned_controllers import PassengerWaitingRule
                decision=PassengerWaitingRule(100).act(env.observe())['G']
                assert decision==(0 if waiting_is_better else 2)
            if hold and env.sim.engine.now==200:actions['G']=0
            score+=sum(env.step(actions).rewards.values())
        scores.append(score);completed.append(env.motion.passengers.summary()['completed_passengers'])
    assert completed==[aboard,aboard+connecting]
    assert (scores[1]>scores[0])==waiting_is_better


def test_storage_movement_waits_for_everyone_to_get_off():
    class StorageRailway(TransferRailway):store=True
    def people(sim):
        return JourneyPassengers([Journey('riders',100,0,(Leg('G','G0','G2','G'),))],
            {'L':'L','G':'G'},capacity=100,boarding_rate=100,alighting_rate=1)
    env=PlannedEnvironment(StorageRailway,people,reward_mode='transfer');env.reset()
    while not env.done:env.step({v:2 if o.active else 0 for v,o in env.observe().items()})
    arrival=env.sim.records['G']['arrival_s']
    movement=next(m for m in env.sim.engine.moves if m['label']=='storage' and m['vehicle_id']=='G')
    assert movement['motion_start_s']>=arrival+100
