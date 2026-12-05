"""Check real L state restoration without recreating or replaying a simulation."""
import argparse,hashlib,json,pickle,sys,time
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'mta_stage1/scripts'))
from collector_environment import make_environment
from training_restart import physical_digest


def main(out):
    out.mkdir(parents=True,exist_ok=False)
    started=time.monotonic()
    env=make_environment(dict(kind='l',hours=1,observation_version='plan_v1'))
    initialization=time.monotonic()-started
    for _ in range(10):
        env.step({k:2 if o.active else 0 for k,o in env.observe().items()})
    started=time.monotonic();payload=pickle.dumps(env,protocol=pickle.HIGHEST_PROTOCOL)
    save_seconds=time.monotonic()-started
    (out/'simulation.pkl').write_bytes(payload)
    started=time.monotonic();restored=pickle.loads(payload);restore_seconds=time.monotonic()-started
    assert physical_digest(env)==physical_digest(restored)
    steps=0
    while not env.done:
        actions={k:2 if o.active else 0 for k,o in env.observe().items()}
        assert env.step(actions)==restored.step(actions)
        steps+=1
    assert physical_digest(env)==physical_digest(restored)
    assert env.sim.engine.moves==restored.sim.engine.moves
    result=dict(purpose='Restoration correctness, not a trained-policy experiment',
        initialization_seconds=initialization,save_seconds=save_seconds,restore_seconds=restore_seconds,
        snapshot_bytes=len(payload),snapshot_sha256=hashlib.sha256(payload).hexdigest(),
        matched_remaining_decisions=steps,matched_moves=len(env.sim.engine.moves),
        final_state_sha256=physical_digest(env),exact=True,
        source_sha256={p.name:hashlib.sha256(p.read_bytes()).hexdigest()
            for p in (ROOT/'mta_stage1/scripts').glob('*.py')})
    (out/'result.json').write_text(json.dumps(result,indent=2))
    print(json.dumps({k:v for k,v in result.items() if k!='source_sha256'},indent=2),flush=True)


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--output-dir',type=Path,required=True)
    main(parser.parse_args().output_dir)
