"""Finite terminal positions for the first warm-up departures, never storage.

The existing plan permits physical starting locations. Requiring every train
to fit inside a yard simultaneously is not necessary for a 24-hour railway.
Only the first departure can use a position, and only if it leaves before the
first scheduled arriving train needs that berth. Shared positions count once.
"""
from collections import defaultdict


def initial_terminal_positions(endpoints,trips,classes,*,margin,preparation_s,passages=()):
    first={};arrivals=defaultdict(list);by_id={e['id']:e for e in endpoints}
    passing=defaultdict(list)
    for p in passages:passing[p['part_id']].append(p)
    for t in sorted(trips,key=lambda t:(t['departure_s'],t['id'])):
        first.setdefault(t['origin'],t)
        p=by_id[t['destination']]['point']
        arrivals[p['part_id']].append((p['centre_m'],classes[t['vehicle_class']]['length'],t['arrival_s']))
    occupied=defaultdict(list);slots=[]
    for endpoint,trip in sorted(first.items(),key=lambda pair:(pair[1]['departure_s'],pair[1]['id'])):
        p=by_id[endpoint]['point'];length=classes[trip['vehicle_class']]['length'];x=p['centre_m'];part=p['part_id']
        lo=x-length/2-margin/2;hi=x+length/2+margin/2
        if any(lo<b-1e-5 and hi>a+1e-5 for a,b in occupied[part]):continue
        incoming=[time for centre,size,time in arrivals[part] if abs(centre-x)<(size+length)/2+margin-1e-5]
        incoming.extend(p['time_s'] for p in passing[part] if lo<p['hi_m']-1e-5 and hi>p['lo_m']+1e-5)
        if incoming and min(incoming)<trip['departure_s']:continue
        occupied[part].append((lo,hi))
        slots.append(dict(id=f'initial-terminal:{endpoint}',part_id=part,centre_m=x,direction=p['direction'],
            protected_from_m=lo,protected_to_m=hi,max_train_length_m=length,compatible_classes=[trip['vehicle_class']],
            purpose='initial_first_departure_only_not_intermediate_or_final_storage',
            initial_moves=[dict(to_platform=endpoint,vehicle_class=trip['vehicle_class'],duration_s=preparation_s,
                path_id=f'initial-terminal:{endpoint}',eligible_trip_ids=[trip['id']])],
            must_leave_by_s=min(incoming) if incoming else None,first_departure_s=trip['departure_s']))
    return slots
