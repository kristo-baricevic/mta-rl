"""Common-loop adapter for the existing L–G physical demonstration.

This adapter does not promote G's demonstration track/fleet assumptions to
validated expanded-network inputs. Journeys come from a fixed scenario file.
"""
from pathlib import Path
import sys,copy
sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'experiments'))
from lg_transfer_demo import LGDemo
from journey_passengers import Journey,Leg,JourneyPassengers


class LGSimulation(LGDemo):
    def __init__(self,hours):
        super().__init__(hours)
        self._stop_journal=[];self._stop_cursors=[0,0]

    @property
    def records(self):return dict(self.l.records,**self.g.records)

    @property
    def stops(self):
        # Append new events, rather than sorting an entire history and moving
        # already-consumed equal-time events across a reader's cursor.
        new=[]
        for i,source in enumerate((self.l.stops,self.g.stops)):
            new.extend(source[self._stop_cursors[i]:]);self._stop_cursors[i]=len(source)
        self._stop_journal.extend(sorted(new,key=lambda r:(r['arrival_s'],r['instance_id'],r['stop_id'])))
        return self._stop_journal


def passenger_factory(config):
    config=copy.deepcopy(config)
    if 'route_assignment' in config and not config['route_assignment']['ready']:
        raise ValueError('Unresolved passenger routes must be resolved before simulation')
    if 'journeys' not in config:
        raise ValueError('Prepare and save fixed passenger journeys before simulation')
    groups=tuple(Journey(r['id'],r['count'],r['arrival_s'],tuple(Leg(**leg) for leg in r['legs']),
                        tuple(r.get('walking_s',())),tuple(r.get('walking_estimate_s',()))) for r in config['journeys'])
    def build(sim):
        services=config.get('services')
        if services is None:
            services={d['instance_id']:'L' for rows in sim.l.duties.values() for d in rows}
            services.update({t['instance_id']:'G' for t in sim.g.inputs['trips']})
        return JourneyPassengers(groups,services,capacity=config['capacity'],
            boarding_rate=config['boarding_rate'],alighting_rate=config['alighting_rate'],
            platform_rate_factors={(r['service'],r['platform']):r['factor'] for r in config.get('platform_rate_factors',[])})
    return build
