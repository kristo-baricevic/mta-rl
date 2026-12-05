import pytest
import torch
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from apex_dqn import Learner,Config


def learner():
    return Learner(Config(seed=7,observation_version='punctuality_v3',batch_size=2,warmup=2))


def test_two_real_collectors_exact_budget_and_unique_episode_ids():
    from parallel_collection import Trainer
    with Trainer(learner(),workers=2,spec={'kind':'mini'},batch_size=8) as t:
        t.run_to(32)
        assert t.accepted==32 and len({b.split(':')[0] for b in t.seen})==2
        assert all(row['pid']!=t.pid for row in t.last_batches)
        assert len({row['pid'] for row in t.last_batches})==2
        t.run_to(37)
        before=t.accepted
        assert t.accept(t.last_batches[0])==0 and t.accepted==before
        t.learner.flush();assert t.learner.examples==37


def test_restart_before_quota_preserves_next_update_and_worker_buffers(tmp_path):
    from parallel_collection import Trainer
    with Trainer(learner(),workers=2,spec={'kind':'mini'},batch_size=8) as a:
        a.run_to(31);a.save(tmp_path/'checkpoint','test-v1')
        with Trainer.restore(tmp_path/'checkpoint','test-v1') as b:
            a.run_to(37);b.run_to(37)
            a.learner.flush();b.learner.flush()
            assert a.accepted==b.accepted==a.learner.examples==b.learner.examples==37
            assert a.learner.updates==b.learner.updates
            assert all(torch.equal(v,b.learner.online.state_dict()[k]) for k,v in a.learner.online.state_dict().items())
            assert a.seen==b.seen


def test_worker_crash_fails_without_accepting_half_a_round(tmp_path):
    from parallel_collection import Trainer
    with Trainer(learner(),workers=2,spec={'kind':'mini'},batch_size=8,timeout=10) as t:
        t.run_to(16);before=t.accepted
        t.processes[1].terminate();t.processes[1].join()
        with pytest.raises(RuntimeError):t.run_to(32)
        assert t.accepted==before
        with pytest.raises(RuntimeError):t.save(tmp_path/'invalid','test')
        with pytest.raises(RuntimeError):t.run_to(32)


def test_wrong_input_identity_rejected(tmp_path):
    from parallel_collection import Trainer
    with Trainer(learner(),workers=1,spec={'kind':'mini'},batch_size=8) as t:
        t.run_to(8);t.save(tmp_path/'checkpoint','test-v1')
    with pytest.raises(ValueError):Trainer.restore(tmp_path/'checkpoint','different')


def test_four_workers_refresh_weights_and_bound_unsent_rows():
    from parallel_collection import Trainer
    with Trainer(learner(),workers=4,spec={'kind':'mini'},batch_size=8) as t:
        t.run_to(32);version=t.learner.updates
        assert version>0
        t.run_to(64)
        assert len({b['pid'] for b in t.last_batches})==4
        assert all(b['requested_version']==version for b in t.last_batches)
        assert all(b['buffered']<=1 for b in t.last_batches)


def test_conflicting_duplicate_is_rejected():
    import copy
    from parallel_collection import Trainer
    with Trainer(learner(),workers=1,spec={'kind':'mini'},batch_size=8) as t:
        t.run_to(8);changed=copy.deepcopy(t.last_batches[0]);changed['rows'][0]['reward']+=1
        with pytest.raises(ValueError):t.accept(changed)
