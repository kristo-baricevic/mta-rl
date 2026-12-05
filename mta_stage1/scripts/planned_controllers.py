"""Public-observation controls for the continuing three-action environment."""
import math
from planned_environment import FEATURES


def depart_when_allowed(observations):
    return {v:2 if o.action_mask[2] else next(i for i,allowed in enumerate(o.action_mask) if allowed)
            for v,o in observations.items()}


class PassengerWaitingRule:
    """Compare saved passenger waiting with the delay to people already aboard.

The boarding rate is the declared per-vehicle (or common) scenario assumption, not a sampled
future outcome. This rule sees the same observation vector and action mask.
"""
    def __init__(self,boarding_rate):
        values=boarding_rate.values() if isinstance(boarding_rate,dict) else [boarding_rate]
        if not boarding_rate or any(type(x) not in (int,float) or not math.isfinite(x) or x<=0 for x in values):
            raise ValueError('Positive boarding rate required')
        self.boarding_rate=dict(boarding_rate) if isinstance(boarding_rate,dict) else boarding_rate

    def act(self,observations):
        result=depart_when_allowed(observations)
        for vehicle,o in observations.items():
            if isinstance(self.boarding_rate,dict):
                if vehicle not in self.boarding_rate:raise ValueError(f'Missing vehicle boarding rate: {vehicle}')
                rate=self.boarding_rate[vehicle]
            else:rate=self.boarding_rate
            # Declared current-stop configuration, shared public metadata. It
            # accounts for stations where only part of the train opens.
            if getattr(o,'boarding_rate',None) is not None:rate=o.boarding_rate
            f=dict(zip(FEATURES,o.vector()))
            if not o.active or not o.action_mask[0] or not f['at_station'] or f['ready_in']>0:continue
            count=min(f['waiting_here']+f['walking_here'],f['free_places_here'])
            if count<=0:continue
            eta=0 if f['waiting_here'] else f['walk_remaining_here']
            needed=max(20.,20*math.ceil((eta+count/rate)/20))
            if needed>f['holding_remaining']:continue
            next_train=f['next_departure_here'] or f['scenario_remaining']
            saved=count*max(0.,next_train-needed)
            imposed=f['onboard']*needed
            if saved>imposed:result[vehicle]=0
        return result
