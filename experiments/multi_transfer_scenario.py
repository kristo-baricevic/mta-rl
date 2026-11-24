"""Synthetic physical-train fixture: three incoming groups, four connections.

Independent approach tracks isolate passenger queue behavior. This is not an
MTA station layout or an expanded-network capacity estimate.
"""
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'mta_stage1/scripts'))
from physical_core import Engine,Protection,Task
from passengers import PassengerGroup,TrainVisit
from live_passengers import IncomingTransfer,LiveTransfers
from rail_environment import RailEnvironment
from controller_interface import DepartWhenAllowed

TRAVEL=1000/20+20/(2*1.1)+20/2
PLAN={'in_a':(100,200),'in_b':(250,350),'in_c':(610,720),
      'c1':(200,240),'c2':(400,440),'c3':(600,640),'c4':(800,840)}

class SeveralTrains:
    def __init__(self,plan=None,cutoff=1000):
        self.plan=dict(PLAN if plan is None else plan);self.cutoff=cutoff
        self.engine=Engine(Protection({k:3000 for k in self.plan},{},length=150,margin=25,cell=25),0)
    def initialize(self):
        def program(trip,arrival,scheduled):
            for i,(a,b) in enumerate([(500,1500),(1500,2500)]):
                departure=arrival-TRAVEL if i==0 else max(self.engine.now+10,scheduled)
                if getattr(self,'passenger_bridge',None):
                    self.passenger_bridge.stop(trip,['origin','transfer'][i],self.engine.now,departure)
                yield Task(f'service:{trip}:{i}',[[dict(segments=[dict(part_id=trip,from_m=a,to_m=b,length_m=1000,speed_cap_m_s=20)])]],departure)
                if getattr(self,'passenger_bridge',None):
                    self.passenger_bridge.arrive(trip,['transfer','destination'][i],self.engine.now)
        for trip,(arrival,departure) in sorted(self.plan.items()):
            self.engine.add(trip,program(trip,arrival,departure),trip,500)

def passengers(reverse=False,minimum_stop=0):
    incoming=[IncomingTransfer('in_'+key,'transfer',PassengerGroup(key,count,0,walk,'transfer','B',intended,'destination'))
              for key,count,walk,intended in [('a',5,50,'c1'),('b',4,50,'c1'),('c',3,40,'c3')]]
    visits=[TrainVisit(trip,'B','transfer',0,PLAN[trip][1],capacity,initial_occupancy=load,
                       minimum_stop_s=minimum_stop if trip=='c4' else 0)
            for trip,capacity,load in [('c1',2,2),('c2',2,2),('c3',3,0),('c4',20,0)]]
    return LiveTransfers(incoming[::-1] if reverse else incoming,visits[::-1] if reverse else visits)

def run(reverse=False,minimum_stop=0,cutoff=1000):
    env=RailEnvironment(simulator_factory=lambda:SeveralTrains(cutoff=cutoff),
                        passenger_factory=lambda:passengers(reverse,minimum_stop))
    env.reset();env.run(DepartWhenAllowed());return env

if __name__=='__main__':
    import json,argparse
    parser=argparse.ArgumentParser();parser.add_argument('--output-dir',type=Path,default=Path(__file__).parent/'multi_transfer_results')
    out=parser.parse_args().output_dir
    out.mkdir(parents=True,exist_ok=False)
    result=run();result.passengers.export(out/'passengers.json')
    (out/'movements.json').write_text(json.dumps(result.sim.engine.moves,indent=2)+'\n')
    checkpoints={str(t):run(cutoff=t).passengers.engine.summary() for t in [240,440,640,840,1000]}
    (out/'checkpoints.json').write_text(json.dumps(checkpoints,indent=2)+'\n')
    lines=['# Several trains and passenger groups','',
           'Synthetic physical-train fixture: three inbound trains, four connecting trains, 12 passengers. Independent approach tracks isolate passenger behavior; this is not an MTA station layout. Times are seconds after the test starts.','',
           'Not started means the group has not yet gotten off its inbound train. All 12 people remain included at every checkpoint.','',
           '| Time | Not started | Walking | Waiting | Boarding | Onboard | Getting off | Completed | Total |', '|---:|---:|---:|---:|---:|---:|---:|---:|---:|']
    for time,s in checkpoints.items():
        state=s['states'];lines.append(f'| {time} | '+ ' | '.join(str(state[k]) for k in ['not_started','walking','waiting','boarding','onboard','alighting','completed'])+f' | {s["accounted_passengers"]} |')
    lines+=['','## Boarding and people left behind','','| Time | Event | Train | Group | People |','|---:|---|---|---|---:|']
    for event in result.passengers.engine.timeline:
        if event['event'] in ['boarding_started','left_behind','connection_missed']:
            lines.append(f'| {event["time_s"]:.3f} | {event["event"]} | {event["trip_id"]} | {event["portion_id"]} | {event["count"]} |')
    (out/'README.md').write_text('\n'.join(lines)+'\n')
    print(json.dumps(result.passengers.engine.summary(),indent=2))
