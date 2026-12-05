import sys
from pathlib import Path
import pytest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))


def test_plan_discount_and_network_capacity():
    from apex_dqn import Config,Learner,ThreeStep
    from collector_environment import make_environment
    from rl_environment import collect
    config=Config.planned();learner=Learner(config)
    assert learner.online.features[0].out_features==256
    env=make_environment(dict(kind='mini',observation_version='plan_v1'))
    rows=list(collect(env,lambda obs:{k:2 if o.active else 0 for k,o in obs.items()},max_steps=3))
    for row in rows:learner.add(row)
    assert learner.replay.rows[0].discount==pytest.approx(2**(-60/1200))


def test_training_rejects_overlap_and_shortened_final_study():
    from training_pipeline import validate_manifest
    spec=dict(kind='mini',observation_version='plan_v1',reward_mode='stop')
    manifest=dict(purpose='development',training_budget=5256,workers=1,seed=7,
        training=[dict(id='train',spec=spec)],validation=[dict(id='validation',spec=spec)],
        testing=[dict(id='test',spec=spec)])
    validate_manifest(manifest)
    manifest['testing'][0]['id']='train'
    with pytest.raises(ValueError,match='overlap'):validate_manifest(manifest)
    manifest['testing'][0]['id']='test';manifest['purpose']='final'
    with pytest.raises(ValueError):validate_manifest(manifest)


def test_plan_update_allowance_and_actor_priorities(tmp_path):
    from apex_dqn import Learner,Config
    from parallel_collection import AsyncTrainer
    spec=dict(kind='mini',observation_version='plan_v1',reward_mode='stop',planned_training=True,training_budget=5256)
    learner=Learner(Config.planned())
    with AsyncTrainer(learner,workers=1,spec=spec,batch_size=256) as trainer:
        trainer.run_to(5000)
        assert learner.updates==0
        trainer.run_to(5256)
        assert learner.updates==1 and learner.config.beta==1
        assert all('initial_priorities' in r for r in trainer.last_batches[0]['rows'])
        assert learner.replay.priorities[:len(learner.replay.rows)].min()>0
        trainer.save(tmp_path/'checkpoint','plan-contract')
        with AsyncTrainer.restore(tmp_path/'checkpoint','plan-contract') as restored:
            assert restored.accepted==5256
            assert restored.learner.updates==1


def test_manifest_rejects_partially_reused_streams_and_false_calendar_labels():
    from training_pipeline import validate_manifest
    import copy
    manifest=dict(purpose='development',training_budget=5256,workers=1,seed=7)
    for index,partition in enumerate(('training','validation','testing')):
        manifest[partition]=[dict(id=partition,random_streams=[f'passengers-{index}',f'failures-{index}'],
            service_date='2026-11-16',service_hours=24,finish_hours=2,
            spec=dict(kind='l',observation_version='plan_v1',service_date='2026-11-16',hours=24))]
    validate_manifest(manifest)
    bad=copy.deepcopy(manifest);bad['testing'][0]['random_streams'][0]='passengers-0'
    with pytest.raises(ValueError,match='overlap'):validate_manifest(bad)
    bad=copy.deepcopy(manifest);bad['training'][0]['spec'].pop('service_date')
    with pytest.raises(ValueError,match='date'):validate_manifest(bad)
    bad=copy.deepcopy(manifest);bad['training'][0]['spec']['hours']=2
    with pytest.raises(ValueError,match='duration'):validate_manifest(bad)
