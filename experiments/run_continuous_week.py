"""Continuous seven-day nominal timetable, retaining every physical train."""
from pathlib import Path
import argparse,sys,json,time


def main(source,out):
    if out.exists():raise FileExistsError(out)
    sys.path.insert(0,str(source/'scripts'))
    from run_physical_baseline import LBaseline
    sim=LBaseline('calibrated_service',168);sim.initialize();rows=[];start=time.monotonic()
    while sim.engine.now<sim.cutoff:
        sim.engine.run(min(sim.cutoff,max(sim.start,sim.engine.now+86400)))
        row=dict(time_s=sim.engine.now,physical_trains=len(sim.engine.positions),
            completed_trips=sum(r['arrival_s'] is not None for r in sim.records.values()),
            pending=len(sim.engine.pending),moving=len(sim.engine.rolling.states))
        rows.append(row);print(json.dumps(row),flush=True)
    result=sim.save_results(out)
    (out/'continuity.json').write_text(json.dumps(dict(midnight_reset=False,engine_instances=1,
        snapshots=rows,wall_seconds=time.monotonic()-start,source_root=str(source)),indent=2))
    assert result['all_requested_trips_completed'] and result['final_storage_complete']
    assert all(r['physical_trains']==25 for r in rows)


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--source-root',type=Path,default=Path('mta_stage1'))
    p.add_argument('--output-dir',type=Path,required=True);a=p.parse_args();main(a.source_root,a.output_dir)
