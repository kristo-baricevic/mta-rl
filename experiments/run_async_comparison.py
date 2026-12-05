"""Fixed-budget development comparison and actual L-worker checkpoint recovery."""
from pathlib import Path
import argparse,json,time,hashlib,resource,sys
from run_punctuality_v2 import evaluate
from parallel_collection import Trainer,AsyncTrainer
from apex_dqn import Learner


def identity():
    paths=[Path(__file__).resolve()]+list(Path('mta_stage1/scripts').glob('*.py'))
    paths+=list(Path('mta_stage1/configs').glob('*.json'))
    paths+=list(Path('mta_stage1/data').glob('*.parquet'))+list(Path('mta_stage1/data').glob('*.json'))
    return hashlib.sha256(json.dumps({str(p):hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted(paths)},sort_keys=True).encode()).hexdigest()


def main(root,budget):
    root.mkdir(parents=True,exist_ok=False)
    source=Path('runs/controlled_disruptions_v2/learner.pt')
    source_hash=hashlib.sha256(source.read_bytes()).hexdigest();code=identity()
    design=dict(budget_per_mode=budget,workers=4,batch_size=256,epsilon=.05,seed=101,
        source=str(source),source_sha256=source_hash,identity=code,
        selection='final fixed-budget model; no selection using evaluation results',
        purpose='bounded engineering comparison, not final research study',
        evaluation='full nominal day, no learning or exploration',
        timing='sequential training including worker startup, excluding checkpoint/evaluation')
    (root/'design.json').write_text(json.dumps(design,indent=2))
    for mode,cls in [('synchronous',Trainer),('asynchronous',AsyncTrainer)]:
        out=root/mode;out.mkdir();learner=Learner.load(source);learner.flush()
        before_examples=learner.examples;before_updates=learner.updates
        started=time.monotonic();last=started;latest={}
        with cls(learner,workers=4,spec={'kind':'l','hours':1},batch_size=256) as t:
            if mode=='asynchronous':t.start(budget)
            while t.accepted<budget:
                if mode=='asynchronous':t.step()
                else:t.run_to(min(budget,t.accepted+1024))
                latest.update({b['worker']:b for b in t.last_batches})
                if time.monotonic()-last>20:
                    print(json.dumps(dict(mode=mode,accepted=t.accepted,budget=budget)),flush=True);last=time.monotonic()
            elapsed=time.monotonic()-started
            learner.flush();assert learner.examples-before_examples==budget
            learner.save(out/'learner.pt')
            result=dict(control_version='punctuality_v3',mode=mode,accepted=t.accepted,
                added_examples=learner.examples-before_examples,updates=learner.updates-before_updates,
                wall_s=elapsed,examples_per_s=budget/elapsed,waiting_s=t.wait_seconds,learning_s=t.learning_seconds,
                worker_jobs=t.jobs,simulated_s=sum(b['simulated_s'] for b in latest.values()),
                conservative_peak_rss_bytes=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss+sum(b['peak_rss_bytes'] for b in latest.values()),
                max_policy_lag_updates=getattr(t,'max_policy_lag',None))
            (out/'summary.json').write_text(json.dumps(result,indent=2));print(json.dumps(result),flush=True)

    # Checkpoint with four genuine L workers still assigned work. A pause
    # acknowledges all outstanding batches before publishing their snapshots.
    with AsyncTrainer(Learner.load(source),workers=4,spec={'kind':'l','hours':1},batch_size=128) as a:
        a.start(4099);a.step();assert a.inflight
        before=a.accepted;start=time.monotonic();a.save(root/'restart',code)
        save_s=time.monotonic()-start;accepted=a.accepted;seen=dict(a.seen)
        assert accepted>before and not a.inflight
    start=time.monotonic()
    with AsyncTrainer.restore(root/'restart',code) as b:
        # A second barrier forces all reconstructed environments to acknowledge
        # readiness; elapsed time includes real replay, not just process spawn.
        b.save(root/'restored',code);restore_s=time.monotonic()-start
        assert b.accepted==accepted and b.seen==seen
        import torch
        first=torch.load(root/'restart/collectors.pt',weights_only=False)
        second=torch.load(root/'restored/collectors.pt',weights_only=False)
        from training_restart import digest
        assert digest(first['snapshots'])==digest(second['snapshots'])
        b.run_to(4099);assert b.accepted==4099 and not b.inflight
        assert all(b.seen[k]==v for k,v in seen.items())
        restart=dict(inflight_before_save=True,accepted_before_save=before,accepted_at_checkpoint=accepted,
            final_accepted=b.accepted,worker_states_and_unsent_buffers_equal=True,accepted_ledger_retained=True,
            save_seconds=save_s,restore_and_verify_seconds=restore_s,
            checkpoint_bytes=sum(p.stat().st_size for p in (root/'restart').iterdir() if p.is_file()),
            method='pause, account for outstanding work, replay actions on restore; not instant snapshots')
        (root/'restart_result.json').write_text(json.dumps(restart,indent=2));print(json.dumps(restart),flush=True)
    for mode in ['synchronous','asynchronous']:
        evaluate(root/mode/'evaluation','learned',root/mode/'learner.pt','punctuality_v3')
    evaluate(root/'timetable','timetable',version='punctuality_v3')
    assert hashlib.sha256(source.read_bytes()).hexdigest()==source_hash
    assert identity()==code


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--output-dir',type=Path,required=True)
    p.add_argument('--budget',type=int,default=100000);a=p.parse_args();main(a.output_dir,a.budget)
