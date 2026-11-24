"""One deliberately synthetic transfer between actual simulated L-line trips."""
from pathlib import Path
import sys,json,time,argparse
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'mta_stage1/scripts'))
from run_physical_baseline import LBaseline
from rail_environment import RailEnvironment
from controller_interface import FollowTimetable
from passengers import PassengerGroup,TrainVisit
from live_passengers import LiveTransfers,IncomingTransfer


def main(output_dir=None):
    out=Path(output_dir) if output_dir else ROOT/'mta_stage1/physical_results/live_transfer_demo'
    if out.exists():raise FileExistsError(out)
    sim=LBaseline('calibrated_service',1)
    stop='L03S'
    candidates=[]
    for duty in sim.all_requested:
        rows=sim.times[duty['source_trip_id']]
        for i,row in enumerate(rows[1:-1],1):
            if row['stop_id']==stop:
                candidates.append((duty['service_epoch_utc_s']+row['departure_s'],duty,rows[i+1]['stop_id']))
    candidates.sort(key=lambda r:(r[0],r[1]['instance_id']))
    first=candidates[0]
    onward=next(r for r in candidates[1:] if r[0]>=first[0]+180)
    later=next(r for r in candidates if r[0]>onward[0])
    destination=onward[2]
    group=PassengerGroup('five_people',5,0,120,stop,'L',onward[1]['instance_id'],destination)
    incoming=IncomingTransfer(first[1]['instance_id'],stop,group,alighting_s=5)
    visits=[TrainVisit(row[1]['instance_id'],'L',stop,0,row[0],capacity,
                       stops=(destination,)) for row,capacity in [(onward,2),(later,10)]]
    env=RailEnvironment(simulator_factory=lambda:sim,passenger_factory=lambda:LiveTransfers([incoming],visits))
    batch=env.reset();controller=FollowTimetable();last=time.monotonic()
    while not env.done:
        batch=env.step(controller.act(batch)).decisions
        if time.monotonic()-last>30:
            print(json.dumps(dict(simulated_hours=(sim.engine.now-sim.start)/3600)),flush=True);last=time.monotonic()
    env.export(out)
    result=env.passengers.engine.summary()
    assert result['successful_connections']==2 and result['missed_connections']==3,result
    assert result['completed_passengers']==5 and result['accounted_passengers']==5,result
    links=env.passengers.links
    inbound=next(r for r in links if r['event']=='physical_inbound_arrival')
    assert all(p.walk_completed_s==inbound['time_s']+125 for p in env.passengers.engine.portions.values())
    # Every passenger departure and destination timestamp must match the
    # corresponding completed movement, not a scheduled or predicted time.
    for p in env.passengers.engine.portions.values():
        rows=sim.times[next(d['source_trip_id'] for ds in sim.duties.values() for d in ds if d['instance_id']==p.boarded_trip)]
        leg=next(i for i,r in enumerate(rows) if r['stop_id']==stop)
        move=next(m for m in sim.engine.moves if m['label']==f'service:{p.boarded_trip}:{leg}')
        assert p.departed_s==move['motion_start_s']
        destination_event=next(r for r in links if r['event']=='physical_destination_arrival' and r['portion_id']==p.portion_id)
        assert destination_event['time_s']==move['end_s']
    (out/'transfer_checks.json').write_text(json.dumps(dict(all_passed=True,physical_timestamps_match=True,summary=result),indent=2)+'\n')
    print(json.dumps(result,indent=2),flush=True)


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--output-dir');args=parser.parse_args()
    main(args.output_dir)
