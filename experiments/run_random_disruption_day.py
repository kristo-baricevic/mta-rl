"""One matched day with and without declared random interruptions."""
from pathlib import Path
import argparse,json,time
from run_punctuality_v2 import environment,timetable_actions
from random_disruptions import Disruptions,entry_events


def main(out,seed):
    out.mkdir(parents=True,exist_ok=False)
    (out/'settings.json').write_text(json.dumps(dict(seed=seed,cars=8,events_per_hour=.125,
        mean_car_miles=50000,repair_mean_s=120,part='BMT-Q-1::part0',
        failure_exposure_includes_warmup=True,incidents_during_finish=False,
        operating_mode='interruptible service and empty movements'),indent=2))
    for mode in ('zero','random'):
        env=environment(24,'punctuality_v3');obs=env.reset();e=env.sim.engine
        gates=entry_events([(env.sim.start,env.sim.end,0 if mode=='zero' else .125)],'BMT-Q-1::part0',120,seed)
        d=Disruptions(e,gates,seed=seed,cars=8,mean_car_miles=None if mode=='zero' else 50000,
            repair_mean_s=120,incidents_until=env.sim.end);last=time.monotonic()
        while not env.done:
            obs=env.step(timetable_actions(env,obs)).observations
            if time.monotonic()-last>30:
                print(json.dumps(dict(mode=mode,hour=(e.now-env.sim.start)/3600,failures=len(d.failures))),flush=True);last=time.monotonic()
        result=env.sim.save_results(out/mode)
        (out/mode/'disruptions.json').write_text(json.dumps(dict(gates=d.gate_history,failures=d.failures,
            car_miles=d.mileage.total,remaining_active=list(d.active)),indent=2))
        assert not result['audit']['occupancy_errors']
        assert not result['audit']['unprotected_body_samples']


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--output-dir',type=Path,required=True)
    p.add_argument('--seed',type=int,default=23);a=p.parse_args();main(a.output_dir,a.seed)
