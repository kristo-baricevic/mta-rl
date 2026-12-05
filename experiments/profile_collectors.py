"""Sequential 1/2/4 collector measurements; one central learner, CPU threads=1."""
from pathlib import Path
import sys,argparse,time,json,resource,platform,hashlib
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'mta_stage1/scripts'))
from parallel_collection import Trainer
from apex_dqn import Learner


def run(out,seconds,counts,checkpoint):
    out.mkdir(parents=True,exist_ok=False)
    (out/'design.json').write_text(json.dumps(dict(seconds_after_warmup=seconds,workers=counts,
        checkpoint=str(checkpoint),checkpoint_sha256=hashlib.sha256(checkpoint.read_bytes()).hexdigest(),
        spec={'kind':'l','hours':1},batch_size=256,torch_threads_per_process=1,
        mode='bounded synchronous collector rounds with central learning',
        rss_measure='sum of per-process peak RSS; conservative, not instantaneous total',platform=platform.platform()),indent=2))
    results=[]
    for count in counts:
        learner=Learner.load(checkpoint,expected_observation_version='punctuality_v3')
        with Trainer(learner,workers=count,spec={'kind':'l','hours':1},batch_size=256,timeout=180) as trainer:
            trainer.run_to(count*256)
            start=time.monotonic();last=start;accepted=trainer.accepted;updates=learner.updates
            wait=trainer.wait_seconds;learning=trainer.learning_seconds;curve=[]
            initial_sim={b['worker']:b['simulated_s'] for b in trainer.last_batches}
            latest={b['worker']:b for b in trainer.last_batches}
            while time.monotonic()-start<seconds:
                trainer.run_to(trainer.accepted+count*256)
                latest.update({b['worker']:b for b in trainer.last_batches})
                if time.monotonic()-last>=30:
                    elapsed=time.monotonic()-start
                    row=dict(workers=count,elapsed_s=elapsed,accepted=trainer.accepted-accepted,
                        transitions_per_s=(trainer.accepted-accepted)/elapsed,
                        peak_rss_gb=(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss+sum(b['peak_rss_bytes'] for b in latest.values()))/1e9)
                    curve.append(row);print(json.dumps(row),flush=True);last=time.monotonic()
                    (out/f'workers_{count}_progress.json').write_text(json.dumps(curve,indent=2))
            elapsed=time.monotonic()-start
            row=dict(workers=count,wall_s=elapsed,accepted=trainer.accepted-accepted,
                transitions_per_s=(trainer.accepted-accepted)/elapsed,updates=learner.updates-updates,
                actor_wait_s=trainer.wait_seconds-wait,learning_s=trainer.learning_seconds-learning,
                simulated_s=sum(b['simulated_s']-initial_sim[i] for i,b in latest.items()),
                parent_peak_rss_bytes=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
                worker_peak_rss_bytes={i:b['peak_rss_bytes'] for i,b in latest.items()},
                max_unsent_transitions=max(b['buffered'] for b in latest.values()))
            results.append(row);(out/'results.json').write_text(json.dumps(results,indent=2))
            print(json.dumps(dict(phase='finished',**row)),flush=True)
    return results


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--output-dir',type=Path,required=True)
    p.add_argument('--seconds',type=float,default=900);p.add_argument('--workers',type=int,nargs='+',default=[1,2,4])
    p.add_argument('--checkpoint',type=Path,default=Path('runs/controlled_disruptions_v2/learner.pt'))
    a=p.parse_args();run(a.output_dir,a.seconds,a.workers,a.checkpoint)
