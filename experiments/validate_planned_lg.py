"""Integration validation, not a training experiment or a final evaluation.

Uses actual L/G trips to check the common 20-second loop and complete journeys.
The 1/100 passenger counts are the plan's holding arithmetic check, not NYC demand.
"""
from pathlib import Path
import sys,json,time,argparse
from dataclasses import asdict
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'mta_stage1/scripts'))
from lg_planned import LGSimulation,passenger_factory
from journey_passengers import Journey,Leg
from planned_environment import PlannedEnvironment


def configuration(sim):
    incoming=[]
    for vehicle,duties in sim.l.duties.items():
        for duty in duties:
            rows=sim.times[duty['source_trip_id']];epoch=duty['service_epoch_utc_s']
            stop=next((r for r in rows if r['stop_id']=='L10S'),None)
            if stop and epoch+rows[0]['departure_s']-10>=sim.start and sim.start+600<=epoch+stop['arrival_s']<sim.start+3600:
                incoming.append((epoch+stop['arrival_s'],duty,rows))
    arrival,duty,rows=min(incoming,key=lambda row:(row[0],row[1]['instance_id']))
    onward=[]
    for trip in sim.g.inputs['trips']:
        stop=next((r for r in trip['stops'] if r['stop_id']=='G29S'),None)
        if stop and trip['stops'][0]['departure_s']-110>=sim.start and stop['departure_s']>=arrival+270+1:
            onward.append((stop['departure_s'],trip))
    _,outgoing=min(onward,key=lambda row:(row[0],row[1]['instance_id']))
    gtrip=outgoing['instance_id'];grows=outgoing['stops'];epoch=duty['service_epoch_utc_s']
    groups=[Journey('transfer',1,epoch+rows[0]['departure_s']-10,
        (Leg('L',rows[0]['stop_id'],'L10S',duty['instance_id']),Leg('G','G29S',grows[-1]['stop_id'],gtrip)),(270,),(270,)),
        Journey('already_aboard',100,grows[0]['departure_s']-110,
        (Leg('G',grows[0]['stop_id'],grows[-1]['stop_id'],gtrip),))]
    return dict(journeys=[asdict(g) for g in groups],capacity=101,boarding_rate=1,alighting_rate=1,
        purpose='Plan contract validation only: one transferring passenger and 100 already aboard; not calibrated demand')


def main(out):
    out.mkdir(parents=True,exist_ok=False)
    config=configuration(LGSimulation(2));(out/'passengers.json').write_text(json.dumps(config,indent=2))
    results={};traces=[]
    for mode in ('stop','transfer'):
        env=PlannedEnvironment(lambda:LGSimulation(2),passenger_factory(config),reward_mode=mode)
        env.reset();reward=0.;steps=0;last=time.monotonic();started=last
        while not env.done:
            result=env.step({v:2 if o.active else 0 for v,o in env.observe().items()})
            reward+=sum(result.rewards.values());steps+=1
            if time.monotonic()-last>30:
                print(json.dumps(dict(mode=mode,steps=steps,simulation_time=env.sim.engine.now)),flush=True);last=time.monotonic()
        bridge=env.motion.passengers;stats=bridge.summary();traces.append(env.sim.stops)
        assert stats['requested_passengers']==101
        assert stats['completed_passengers']==101,stats
        assert not env.sim.engine.audit()['occupancy_errors']
        results[mode]=dict(passengers=stats,total_team_reward=reward,steps=steps,fleet=len(env.fleet),
            wall_seconds=time.monotonic()-started,stop_events=len(env.motion.reward_events),
            assumptions=env.sim.g.inputs['assumptions'])
        (out/(mode+'_reward_intervals.json')).write_text(json.dumps(env.reward.history))
        (out/(mode+'_journeys.json')).write_text(json.dumps(bridge.snapshot()))
    assert traces[0]==traces[1]
    assert results['stop']['passengers']==results['transfer']['passengers']
    p=results['transfer']['passengers']
    expected=results['stop']['total_team_reward']+p['successful_connections']-.1*p['person_seconds']/60-p['unfinished_passengers']
    assert abs(results['transfer']['total_team_reward']-expected)<1e-6
    results['checks']=dict(same_physical_outcomes=True,shared_reward_arithmetic=True,all_101_journeys_retained=True)
    (out/'results.json').write_text(json.dumps(results,indent=2));print(json.dumps(results,indent=2),flush=True)


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--output-dir',type=Path,required=True)
    main(p.parse_args().output_dir)
