import os
import signal
import time
from pathlib import Path
import sys
import pytest
import torch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from apex_dqn import Learner,Config


def learner():
    return Learner(Config(seed=7,observation_version='punctuality_v3',batch_size=2,warmup=2))


def trainer_class():
    import parallel_collection
    assert hasattr(parallel_collection,'AsyncTrainer'), 'Asynchronous collection is not implemented'
    return parallel_collection.AsyncTrainer


def test_fast_worker_progresses_without_waiting_for_paused_peer():
    cls=trainer_class()
    with cls(learner(),workers=2,spec={'kind':'mini'},batch_size=8,timeout=10) as t:
        t.run_to(32)
        t.start(200)
        os.kill(t.processes[1].pid,signal.SIGSTOP)
        try:
            for _ in range(4):t.step()
            assert t.accepted>=64 and 1 in t.inflight
            assert len(t.inflight)<=2
        finally:os.kill(t.processes[1].pid,signal.SIGCONT)
        t.run_to(201)
        assert t.accepted==201 and not t.inflight


def test_blocked_weight_send_times_out_instead_of_hanging():
    import threading
    cls=trainer_class()
    with cls(learner(),workers=1,spec={'kind':'mini'},batch_size=8) as t:
        t.run_to(16);t.timeout=.1
        pid=t.processes[0].pid;os.kill(pid,signal.SIGSTOP)
        rescue=threading.Timer(1,lambda:os.kill(pid,signal.SIGCONT));rescue.start()
        try:
            with pytest.raises(RuntimeError):t.start(100)
            assert t.failed
        finally:
            rescue.cancel();os.kill(pid,signal.SIGCONT);rescue.join()


def test_collector_runs_while_real_learner_updates():
    cls=trainer_class();l=learner();observed=[]
    with cls(l,workers=1,spec={'kind':'mini'},batch_size=8) as t:
        original=l.train
        def slow_update():
            time.sleep(.05)
            observed.append(bool(t.inflight) and t.connections[0].poll())
            return original()
        l.train=slow_update
        t.run_to(48)
        assert any(observed), 'Collector did not finish work during learning'
        assert l.updates>0


def test_save_drains_inflight_and_single_worker_continuation_matches(tmp_path):
    cls=trainer_class()
    with cls(learner(),workers=1,spec={'kind':'mini'},batch_size=8) as a:
        a.start(77);a.step()
        assert a.inflight
        a.save(tmp_path/'checkpoint','v1')
        assert not a.inflight and a.accepted==16
        with cls.restore(tmp_path/'checkpoint','v1') as b:
            assert b.budget==77 and b.accepted==16 and a.seen==b.seen
            a.run_to(77);b.run_to(77)
            assert a.accepted==b.accepted==77
            assert a.seen==b.seen
            assert all(torch.equal(v,b.learner.online.state_dict()[k]) for k,v in a.learner.online.state_dict().items())


def test_four_worker_restart_preserves_accounting_and_partial_budget(tmp_path):
    cls=trainer_class()
    with cls(learner(),workers=4,spec={'kind':'mini'},batch_size=8) as a:
        a.start(101);a.step();a.save(tmp_path/'checkpoint','v1')
        accepted=a.accepted;seen=dict(a.seen)
    with cls.restore(tmp_path/'checkpoint','v1') as b:
        assert b.accepted==accepted and b.seen==seen
        b.run_to(101)
        assert b.accepted==101 and not b.inflight
        assert all(b.seen[k]==v for k,v in seen.items())
        before=b.accepted;assert b.accept(b.last_batches[0])==0 and b.accepted==before
        b.learner.flush();assert b.learner.examples==101
        assert all(j>0 for j in b.jobs)
    with pytest.raises(ValueError):cls.restore(tmp_path/'checkpoint','wrong')
    file=tmp_path/'checkpoint'/'collectors.pt';file.write_bytes(b'broken')
    with pytest.raises(ValueError):cls.restore(tmp_path/'checkpoint','v1')


def test_worker_failure_prohibits_continuation_and_checkpoint(tmp_path):
    cls=trainer_class()
    with cls(learner(),workers=2,spec={'kind':'mini'},batch_size=8) as t:
        t.run_to(32);t.timeout=2;t.processes[0].terminate();t.processes[0].join()
        with pytest.raises(RuntimeError):t.run_to(100)
        with pytest.raises(RuntimeError):t.save(tmp_path/'bad','v1')
        with pytest.raises(RuntimeError):t.run_to(100)
