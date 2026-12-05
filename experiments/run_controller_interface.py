"""Exercise the public controller interface and compare every saved event record."""
from pathlib import Path
import sys,json,argparse,hashlib,time
import pyarrow.parquet as pq
REPO=Path(__file__).resolve().parents[1];ROOT=REPO/'mta_stage1'
sys.path.insert(0,str(ROOT/'scripts'))
from rail_environment import RailEnvironment
from controller_interface import FollowTimetable,DepartWhenAllowed
from summarize_punctuality import summarize

def main(mode,output_dir=None,serializable_programs=False):
    out=ROOT/'physical_results'/f'interface_{mode}_24h'
    if output_dir is not None:out=Path(output_dir)
    if out.exists():raise FileExistsError(out)
    reference=ROOT/'physical_results'/('calibrated_service_24h' if mode=='timetable' else 'controller_comparison_maximum_speed_24h')
    manifest=json.loads((ROOT/'data/bundle_manifest.json').read_text())
    if mode=='timetable':
        verified=0
        for row in manifest['files']:
            if row['path'].startswith('physical_results/calibrated_service_24h/'):
                assert hashlib.sha256((ROOT/row['path']).read_bytes()).hexdigest()==row['sha256'],row['path'];verified+=1
        assert verified>0
    factory=None
    if serializable_programs:
        from run_physical_baseline import LBaseline
        def factory():
            sim=LBaseline('calibrated_service',24)
            sim.engine.serializable_programs=True
            return sim
    env=RailEnvironment(simulator_factory=factory);batch=env.reset();controller=FollowTimetable() if mode=='timetable' else DepartWhenAllowed()
    started=time.monotonic();last=started
    while not env.done:
        batch=env.step(controller.act(batch)).decisions
        if time.monotonic()-last>30:
            print(json.dumps(dict(mode=mode,simulated_hours=(env.sim.engine.now-env.sim.fleet['initial_setup_utc_s'])/3600,steps=env.sequence)),flush=True);last=time.monotonic()
    summary=env.export(out)
    comparisons={}
    for name in ['trips','stops','movements','protection_waits','resolved_duties','terminal_and_yard_waits']:
        a=pq.read_table(out/(name+'.parquet')).to_pylist();b=pq.read_table(reference/(name+'.parquet')).to_pylist()
        comparisons[name]=dict(rows=len(a),exact_match=a==b)
    for name in ['final_positions.json','terminal_claims.json','dispatch_deferrals.json','protection_rules.json','resolved_movements.json']:
        comparisons[name]=dict(exact_match=json.loads((out/name).read_text())==json.loads((reference/name).read_text()))
    result=dict(controller=type(controller).__name__,serializable_programs=serializable_programs,reference=str(reference.relative_to(REPO)),wall_seconds=time.monotonic()-started,
        metrics=summarize(out),comparisons=comparisons,all_exact=all(r['exact_match'] for r in comparisons.values()))
    (out/'reference_comparison.json').write_text(json.dumps(result,indent=2)+'\n')
    print(json.dumps(result,indent=2),flush=True)
    assert result['all_exact'], 'Records differ; see reference_comparison.json'
    assert summary['all_requested_trips_completed'] and summary['final_storage_complete']
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('mode',choices=['timetable','maximum_speed']);p.add_argument('--output-dir')
    p.add_argument('--serializable-programs',action='store_true')
    args=p.parse_args();main(args.mode,args.output_dir,args.serializable_programs)
