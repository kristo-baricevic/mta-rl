"""Approved motion assumptions applied to expanded-service geometry.

Offsets describe the train centre. Switch restrictions extend half a train
beyond either end so every car observes the limit. Geometry seams are not stops.
"""
import copy
import math
from physical_core import Motion


def restricted_segments(segments,switch_parts,train_length,mainline_cap,switch_cap):
    placed=[];slow=[];distance=0.
    for s in segments:
        length=abs(s['to_m']-s['from_m'])
        if abs(length-s['length_m'])>1e-5:raise ValueError('Inconsistent segment length')
        if length<=1e-7:continue
        placed.append((distance,distance+length,s))
        if s['part_id'] in switch_parts:slow.append((distance-train_length/2,distance+length+train_length/2))
        distance+=length
    result=[]
    for start,end,s in placed:
        cuts=sorted({start,end}|{x for lo,hi in slow for x in (lo,hi) if start<x<end})
        sign=1 if s['to_m']>s['from_m'] else -1
        for a,b in zip(cuts,cuts[1:]):
            restricted=any(lo<=(a+b)/2<=hi for lo,hi in slow)
            result.append(dict(s,from_m=s['from_m']+sign*(a-start),to_m=s['from_m']+sign*(b-start),
                length_m=b-a,speed_cap_m_s=min(mainline_cap,switch_cap) if restricted else mainline_cap,
                speed_restriction_roles=['crossover'] if restricted else []))
    return result


def time_movement(movement,switch_parts,train_length,mainline_cap,switch_cap,acceleration,braking,minimum_preparation_s=0,minimum_initial_pause_s=0):
    result=copy.deepcopy(movement);motion=0.;preparation=0.
    initial_extra=max(0.,minimum_initial_pause_s-result['phases'][0].get('pause_before_s',0.))
    if initial_extra:result['phases'][0]['pause_before_s']=result['phases'][0].get('pause_before_s',0.)+initial_extra
    extra=max(0.,minimum_preparation_s-sum(p.get('pause_before_s',0.) for p in result['phases']))
    if extra:result['phases'][0]['pause_before_s']=result['phases'][0].get('pause_before_s',0.)+extra
    result['additional_preparation_s']=initial_extra+extra
    for phase in result['phases']:
        phase['segments']=restricted_segments(phase['segments'],switch_parts,train_length,mainline_cap,switch_cap)
        seconds=Motion(phase['segments'],acceleration=acceleration,braking=braking).duration if phase['segments'] else 0.
        phase['motion_seconds']=seconds;motion+=seconds
        preparation+=phase.get('pause_before_s',0.)
    result.update(motion_seconds=motion,preparation_seconds=preparation,planning_seconds=math.ceil(motion+preparation),
                  timing_basis='approved_speed_acceleration_braking_and_reversal_preparation',
                  physical_execution_verified=False)
    return result
