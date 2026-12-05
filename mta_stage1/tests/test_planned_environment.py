"""Plan contracts: physical agents, three speed actions, shared interval rewards."""
import sys
from pathlib import Path
import pytest
import torch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from collector_environment import MiniRailway
from rl_environment import collect


def environment(**kwargs):
    from planned_environment import PlannedEnvironment
    return PlannedEnvironment(MiniRailway, **kwargs)


def test_physical_agent_survives_trip_change_and_idle_time():
    env=environment(); rows=list(collect(env,lambda obs:{k:2 if o.active else 0 for k,o in obs.items()}))
    assert {r['trip_id'] for r in rows}=={'train'}
    assert len(rows)==30 and sum(r['terminated'] for r in rows)==1
    assert not any(r['truncated'] for r in rows)
    assert sum(r['reward'] for r in rows)==4
    assert {'out','back'}<={r['observation'].trip_id for r in rows}
    assert any(not r['observation'].active for r in rows)
    assert rows[-1]['terminated'] and rows[-1]['next_observation'] is None


def test_three_actions_change_actual_speed_and_reject_old_indices():
    env=environment(); env.reset()
    with pytest.raises(ValueError):env.step({'train':4})
    assert env.sim.engine.now==0
    env.step({'train':2}); fast=env.observe()['train'].speed_m_s
    env.step({'train':1}); assert env.observe()['train'].speed_m_s<=10 and fast>10
    env.step({'train':0}); assert env.observe()['train'].speed_m_s==0


def test_collection_pause_does_not_end_vehicle_episode():
    env=environment(); rows=list(collect(env,lambda obs:{k:2 if o.active else 0 for k,o in obs.items()},max_steps=2))
    assert not rows[-1]['terminated'] and not rows[-1]['truncated']
    assert env.sim.engine.now==40
    assert next(collect(env,lambda obs:{k:2 for k in obs},max_steps=1))['observation'].time_s==40


def test_plan_schema_trains_and_roundtrips_three_action_checkpoint(tmp_path):
    from apex_dqn import Learner,Config
    env=environment(); env.reset()
    learner=Learner(Config(observation_version='plan_v1',batch_size=2,warmup=2))
    for row in collect(env,lambda obs:{k:2 if o.active else 0 for k,o in obs.items()}):learner.add(row)
    assert learner.train() is not None
    assert all(len(row.next_mask)==3 for row in learner.replay.rows)
    assert learner.online.advantage.out_features==3
    path=tmp_path/'learner.pt'; learner.save(path)
    restored=Learner.load(path,expected_observation_version='plan_v1')
    assert learner.train()==restored.train()
    assert all(torch.equal(v,restored.online.state_dict()[k]) for k,v in learner.online.state_dict().items())


def test_shared_reward_counts_time_and_final_penalty_only_once():
    from planned_environment import SharedReward
    reward=SharedReward(('a','idle'),mode='transfer')
    # 2 stops, 3 people connect, 10 passenger-minutes: (2+3-1)/2.
    assert reward.interval(2,3,600,5,False)=={'a':2,'idle':2}
    assert reward.interval(0,0,0,5,True)=={'a':-2.5,'idle':-2.5}
    with pytest.raises(RuntimeError):reward.interval(0,0,0,5,True)
    stop=SharedReward(('a','idle'),mode='stop')
    assert stop.interval(2,3,600,5,True)=={'a':1,'idle':1}


def test_plan_actions_use_common_spawned_collection_and_restart(tmp_path):
    from apex_dqn import Learner,Config
    from parallel_collection import AsyncTrainer
    spec=dict(kind='mini',observation_version='plan_v1',reward_mode='stop')
    learner=Learner(Config(observation_version='plan_v1',batch_size=2,warmup=2))
    with AsyncTrainer(learner,workers=1,spec=spec,batch_size=8) as original:
        original.run_to(35);original.save(tmp_path/'checkpoint','plan-test')
        with AsyncTrainer.restore(tmp_path/'checkpoint','plan-test') as restored:
            original.run_to(43);restored.run_to(43)
            assert original.seen==restored.seen
            assert original.accepted==restored.accepted==43
            assert all(torch.equal(v,restored.learner.online.state_dict()[k]) for k,v in learner.online.state_dict().items())


def test_holding_limit_masks_hold_without_changing_the_timetable():
    env=environment();env.reset()
    for _ in range(6):env.step({'train':0})
    assert env.observe()['train'].action_mask==(False,True,True)
    with pytest.raises(ValueError):env.step({'train':0})
    env.step({'train':2});assert env.sim.engine.positions['train'][1]>500
    assert env.sim.times['out'][0]['arrival_s']==0


def test_part_one_keeps_individual_stop_rewards_and_trip_endings():
    env=environment(part=1)
    rows=list(collect(env,lambda obs:{k:2 for k in obs}))
    assert {r['trip_id'] for r in rows}=={'out','back'}
    assert sum(r['reward'] for r in rows)==4
    assert sum(r['terminated'] for r in rows)==2
    assert not any(r['truncated'] for r in rows)


def test_part_one_true_horizon_does_not_bootstrap_unfinished_trip():
    class Short(MiniRailway):
        def __init__(self):super().__init__();self.cutoff=25
    from planned_environment import PlannedEnvironment
    rows=list(collect(PlannedEnvironment(Short,part=1),lambda obs:{k:2 for k in obs}))
    assert rows[-1]['terminated'] and rows[-1]['next_observation'] is None


def test_nearby_train_and_track_features_use_current_physical_state():
    from planned_environment import FEATURES,PlannedEnvironment
    from physical_core import Task
    class Blocked(MiniRailway):
        def initialize(self):
            def parked():
                yield Task('storage',[[dict(segments=[dict(part_id='track',from_m=1400,to_m=1700,length_m=300,speed_cap_m_s=20)])]],10000)
            self.engine.add('parked',parked(),'track',1400)
            super().initialize()
    env=PlannedEnvironment(Blocked);env.reset()
    values=dict(zip(FEATURES,env.observe()['train'].vector()))
    assert values['nearby_0_distance']==900
    assert values['nearby_0_speed']==0
    assert values['nearby_0_valid']==1
    assert values['track_0_limit']==20
    assert values['track_0_valid']==1


def test_training_starts_after_timetable_warmup_without_resetting_trains():
    class Warm(MiniRailway):
        def __init__(self):super().__init__();self.start=200
    from planned_environment import PlannedEnvironment
    env=PlannedEnvironment(Warm);env.reset()
    assert env.sim.engine.now==200
    assert len(env.sim.stops)>0 and env.motion.reward_events==[]
    warm_stops=len(env.sim.stops)
    rows=list(collect(env,lambda obs:{k:2 if o.active else 0 for k,o in obs.items()}))
    assert sum(r['reward'] for r in rows)==4-warm_stops
    assert set(env.sim.engine.initial_positions)=={'train'}
