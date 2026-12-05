"""Profile the planned asynchronous learner using declared scenario inputs.

The default is the plan's 15 minutes per worker configuration, after initial
collection and all workers' first results. Short runs only test this tool.
This never selects or changes a final experiment's training allowance.
"""
import argparse,hashlib,json,platform,resource,shutil,sys,time
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'mta_stage1/scripts'))
from apex_dqn import Config,Learner
from parallel_collection import AsyncTrainer
from training_pipeline import validate_manifest


def rss_bytes():
    value=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return value if sys.platform=='darwin' else value*1024


def profile(manifest,out,seconds=900,counts=(1,2,4)):
    validate_manifest(manifest)
    if seconds<=0 or not counts or any(c not in (1,2,4) for c in counts):raise ValueError('Invalid profile duration or worker counts')
    out.mkdir(parents=True,exist_ok=False)
    identity=hashlib.sha256(json.dumps(manifest,sort_keys=True).encode()).hexdigest()
    design=dict(manifest=manifest,manifest_sha256=identity,seconds_after_initial_collection=seconds,
        workers=list(counts),platform=platform.platform(),
        purpose='Compute measurement only; does not select a scientific training budget',
        memory_measure='Sum of parent and per-worker peak resident memory; conservative, not simultaneous usage',
        source_sha256={p.name:hashlib.sha256(p.read_bytes()).hexdigest()
            for p in (ROOT/'mta_stage1/scripts').glob('*.py')})
    (out/'design.json').write_text(json.dumps(design,indent=2))
    results=[]
    for count in counts:
        learner=Learner(Config.planned(manifest['seed']))
        spec=dict(kind='scenario_set',scenarios=[r['spec'] for r in manifest['training']],
            reward_mode=manifest.get('reward_mode','stop'),observation_version='plan_v1',
            planned_training=True,training_budget=manifest['training_budget'])
        initial_started=time.monotonic()
        with AsyncTrainer(learner,workers=count,spec=spec,batch_size=256,timeout=600,seed=manifest['seed']+10000) as trainer:
            trainer.start(manifest['training_budget']);latest={}
            while trainer.accepted<5000 or len(latest)<count:
                row=trainer.step()
                if row is None:raise ValueError('Declared profiling allowance ended before every worker initialized')
                latest[row['worker']]=row
            initial_seconds=time.monotonic()-initial_started
            start=time.monotonic();last=start;accepted=trainer.accepted;updates=learner.updates
            learning=trainer.learning_seconds;waiting=trainer.wait_seconds
            initial_sim={i:r['simulated_s'] for i,r in latest.items()};curve=[];limit=None
            while time.monotonic()-start<seconds:
                row=trainer.step()
                if row is None:
                    limit='declared_transition_allowance_exhausted';break
                latest[row['worker']]=row
                memory=rss_bytes()+sum(r['peak_rss_bytes']*(1 if sys.platform=='darwin' else 1024) for r in latest.values())
                disk=shutil.disk_usage(out)
                if memory>20*1024**3:limit='20_GiB_memory_limit';break
                if disk.free/disk.total<.25:limit='25_percent_free_disk_limit';break
                if time.monotonic()-last>=30:
                    elapsed=time.monotonic()-start
                    progress=dict(workers=count,wall_s=elapsed,accepted=trainer.accepted-accepted,
                        transitions_per_s=(trainer.accepted-accepted)/elapsed,peak_memory_bytes=memory)
                    curve.append(progress);print(json.dumps(progress),flush=True);last=time.monotonic()
                    (out/f'workers_{count}_progress.json').write_text(json.dumps(curve,indent=2))
            elapsed=time.monotonic()-start
            measured_accepted=trainer.accepted;measured_updates=learner.updates
            measured_learning=trainer.learning_seconds-learning;measured_waiting=trainer.wait_seconds-waiting
            simulated=sum(r['simulated_s']-initial_sim[i] for i,r in latest.items())
            checkpoint_bytes=save_seconds=None
            if limit not in ('20_GiB_memory_limit','25_percent_free_disk_limit'):
                checkpoint=out/f'workers_{count}_checkpoint';saving=time.monotonic()
                trainer.save(checkpoint,identity);save_seconds=time.monotonic()-saving
                checkpoint_bytes=sum(p.stat().st_size for p in checkpoint.rglob('*') if p.is_file())
            result=dict(workers=count,initialization_and_initial_collection_s=initial_seconds,
                measured_wall_s=elapsed,accepted_transitions=measured_accepted-accepted,
                transitions_per_s=(measured_accepted-accepted)/elapsed,updates=measured_updates-updates,
                learning_s=measured_learning,collector_wait_s=measured_waiting,
                summed_simulated_s=simulated,summed_simulated_s_per_wall_s=simulated/elapsed,
                peak_memory_bytes=rss_bytes()+sum(r['peak_rss_bytes']*(1 if sys.platform=='darwin' else 1024) for r in latest.values()),
                cpu_threads_per_process=1,checkpoint_bytes=checkpoint_bytes,checkpoint_save_s=save_seconds,
                accepted_after_checkpoint_drain=trainer.accepted,limit=limit,
                completed_required_duration=seconds>=900 and elapsed>=900 and limit is None)
            results.append(result);(out/'results.json').write_text(json.dumps(results,indent=2))
            print(json.dumps(result),flush=True)
    return results


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--manifest',type=Path,required=True)
    parser.add_argument('--output-dir',type=Path,required=True)
    parser.add_argument('--seconds',type=float,default=900)
    parser.add_argument('--workers',type=int,nargs='+',default=[1,2,4])
    args=parser.parse_args()
    results=profile(json.loads(args.manifest.read_text()),args.output_dir,args.seconds,args.workers)
    if not all(r['completed_required_duration'] for r in results):sys.exit(2)
