"""Real L-line replay restart across midnight and a pending entry closure."""
from pathlib import Path
import json,time,hashlib,torch,argparse
from run_punctuality_v2 import environment,timetable_actions
from apex_dqn import Learner,Config
from random_disruptions import Disruptions,EntryClosure
from training_restart import Session
from parallel_collection import Trainer


def factory():
    env=environment(24,'punctuality_v3');env.reset()
    start=env.sim.start
    Disruptions(env.sim.engine,gates=[EntryClosure('midnight','BMT-Q-1::part0',start-20,start+120)])
    return env


def main(out):
    out.mkdir(parents=True,exist_ok=False)
    files=[Path(__file__)]+list(Path('mta_stage1/scripts').glob('*.py'))+list(Path('mta_stage1/configs').glob('*.json'))+list(Path('mta_stage1/data').glob('*.parquet'))+list(Path('mta_stage1/data').glob('*.json'))
    identity=hashlib.sha256(json.dumps({str(p):hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(files)},sort_keys=True).encode()).hexdigest()
    session=Session(factory(),Learner(Config(seed=7,observation_version='punctuality_v3')),identity)
    last=time.monotonic()
    while session.env.sim.engine.now<session.env.sim.start:
        session.step(timetable_actions(session.env,session.env.observe()))
        if time.monotonic()-last>30:
            print(json.dumps(dict(check='restart',seconds_to_midnight=session.env.sim.start-session.env.sim.engine.now)),flush=True);last=time.monotonic()
    assert 'midnight' in session.env.sim.engine.disruptions.gates
    session.save(out/'single')
    restored=Session.restore(out/'single',factory,identity)
    for _ in range(8):
        actions=timetable_actions(session.env,session.env.observe())
        assert session.step(actions)==restored.step(actions)
    assert session.state_digest()==restored.state_digest()
    assert all(torch.equal(v,restored.learner.online.state_dict()[k]) for k,v in session.learner.online.state_dict().items())
    single=dict(accepted=session.accepted,updates=session.learner.updates,restore_seconds=restored.restore_seconds,
        state_equal=True,next_updates_equal=True,physical_trains=len(session.env.sim.engine.positions),
        crossed_midnight=True,closure_cleared='midnight' not in session.env.sim.engine.disruptions.gates)
    del session,restored
    source=Path('runs/controlled_disruptions_v2/learner.pt')
    with Trainer(Learner.load(source),workers=2,spec={'kind':'l','hours':1},batch_size=128) as a:
        a.run_to(512);a.save(out/'parallel',identity)
        with Trainer.restore(out/'parallel',identity) as b:
            a.run_to(537);b.run_to(537)
            assert a.accepted==b.accepted==537 and a.seen==b.seen
            assert all(torch.equal(v,b.learner.online.state_dict()[k]) for k,v in a.learner.online.state_dict().items())
    result=dict(single=single,parallel=dict(workers=2,accepted=537,next_updates_equal=True,accepted_batches_equal=True),
        identity=identity,checkpoint_bytes=sum(p.stat().st_size for p in out.rglob('*') if p.is_file()),
        method='barrier checkpoint plus deterministic environment replay; not instant snapshots')
    (out/'result.json').write_text(json.dumps(result,indent=2));print(json.dumps(result),flush=True)


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--output-dir',type=Path,default=Path('runs/l_reliability/restart'))
    main(p.parse_args().output_dir)
