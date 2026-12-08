"""Offline finite-fleet assignment from explicitly supplied operating inputs.

This implements the plan's earliest-available compatible-vehicle rule. It does
not invent terminal movements, storage slots, or extra trains during a run.
Physical feasibility still requires execution with the common protection engine.
"""
import math
from collections import defaultdict


class FleetAssignmentError(ValueError):
    def __init__(self,message,details):
        super().__init__(message);self.details=details


def _hungarian(cost):
    n=len(cost);m=len(cost[0])
    u=[0.]*(n+1);v=[0.]*(m+1);p=[0]*(m+1);way=[0]*(m+1)
    for i in range(1,n+1):
        p[0]=i;j0=0;minv=[math.inf]*(m+1);used=[False]*(m+1)
        while True:
            used[j0]=True;i0=p[j0];delta=math.inf;j1=0;r0=cost[i0-1]
            for j in range(1,m+1):
                if not used[j]:
                    cur=r0[j-1]-u[i0]-v[j]
                    if cur<minv[j]:minv[j]=cur;way[j]=j0
                    if minv[j]<delta:delta=minv[j];j1=j
            for j in range(m+1):
                if used[j]:u[p[j]]+=delta;v[j]-=delta
                else:minv[j]-=delta
            j0=j1
            if p[j0]==0:break
        while True:
            j1=way[j0];p[j0]=p[j1];j0=j1
            if j0==0:break
    ans=[-1]*n
    for j in range(1,m+1):
        if p[j]>0:ans[p[j]-1]=j-1
    return ans


def _optimize_initial_slots(initial,assignments,trips_by_id,slots,setup_s):
    """Globally match initial yard vehicles to compatible yard slots by minimum put-in time."""
    yard_vs=[v for v in initial if not v['slot_id'].startswith('initial-terminal:')]
    yard_slots=[s for s in sorted(slots.values(),key=lambda s:s['id']) if not s['id'].startswith('initial-terminal:')]
    if not yard_vs or len(yard_vs)>len(yard_slots):return
    first_assign={}
    for a in assignments:first_assign.setdefault(a['vehicle_id'],a)
    big=1e12;cost=[[big]*len(yard_slots) for _ in yard_vs];best_move={}
    for i,v in enumerate(yard_vs):
        a=first_assign[v['vehicle_id']];tr=trips_by_id[a['trip_id']];vc=v['vehicle_class']
        for j,s in enumerate(yard_slots):
            compat=s.get('compatible_classes',[s.get('vehicle_class')])
            if vc not in compat:continue
            obs=s.get('access_obstructions',0)
            for m in s['initial_moves']:
                if m.get('vehicle_class',vc)!=vc:continue
                if m.get('eligible_trip_ids') is not None and tr['id'] not in m['eligible_trip_ids']:continue
                ready=setup_s+m['duration_s']
                if m['to_platform']==tr['origin'] and ready<=tr['departure_s']:
                    c=obs*1e6+m['duration_s']
                    if c<cost[i][j]:
                        cost[i][j]=c;best_move[(i,j)]=(ready,m['path_id'])
    match=_hungarian(cost)
    if any(cost[i][j]>=big for i,j in enumerate(match)):return
    for i,j in enumerate(match):
        v=yard_vs[i];s=yard_slots[j];ready,mid=best_move[(i,j)]
        v['slot_id']=s['id']
        a=first_assign[v['vehicle_id']];a['movement_id']=mid;a['nominal_ready_s']=ready


def assign_fleet(trips,initial_slots,transitions,*,setup_s,reuse_policy='earliest'):
    def valid(x):return type(x) in (int,float) and math.isfinite(x) and x>=0
    if not valid(setup_s):raise ValueError('Invalid setup time')
    if reuse_policy not in ('earliest','latest_local'):
        raise ValueError(f'Unknown reuse policy: {reuse_policy}')
    trips=sorted(trips,key=lambda t:(t['departure_s'],t['id']))
    if len({t['id'] for t in trips})!=len(trips):raise ValueError('Duplicate requested trip')
    slots={s['id']:s for s in initial_slots}
    if len(slots)!=len(initial_slots):raise ValueError('Duplicate initial storage slot')
    for trip in trips:
        if not valid(trip['departure_s']) or not valid(trip['arrival_s']) or not setup_s<=trip['departure_s']<trip['arrival_s']:
            raise ValueError('Invalid scheduled trip times')
    for move in [*transitions,*(m for s in initial_slots for m in s['initial_moves'])]:
        if not move.get('path_id') or not valid(move['duration_s']):raise ValueError('Declared movement and nonnegative duration required')
    indexed=defaultdict(list)
    for move in transitions:indexed[move['vehicle_class'],move['from_platform'],move['to_platform']].append(move)
    vehicles={};assignments=[];initial=[];used=set()
    for trip in trips:
        eligible=[]
        for vehicle,state in vehicles.items():
            if state['vehicle_class']!=trip['vehicle_class']:continue
            for move in indexed[trip['vehicle_class'],state['platform'],trip['origin']]:
                if move.get('to_pattern') and move['to_pattern']!=trip.get('pattern_id'):continue
                ready=state['available_s']+move['duration_s']
                if ready<=trip['departure_s']:
                    is_local=move.get('local_terminal',state['platform']==trip['origin'])
                    if reuse_policy=='latest_local' and is_local:
                        eligible.append((0,-state['available_s'],move['duration_s'],ready,vehicle,move['path_id']))
                    else:
                        eligible.append((0 if is_local else 1,ready,move['duration_s'],ready,vehicle,move['path_id']))
        if eligible:
            _,_,_,ready,vehicle,movement=min(eligible)
            previous=vehicles[vehicle]['trip_id']
        else:
            candidates=[]
            for slot_id,slot in slots.items():
                compatible=slot.get('compatible_classes',[slot.get('vehicle_class')])
                if slot_id in used or trip['vehicle_class'] not in compatible:continue
                for move in slot['initial_moves']:
                    if move.get('vehicle_class',trip['vehicle_class'])!=trip['vehicle_class']:continue
                    if move.get('eligible_trip_ids') is not None and trip['id'] not in move['eligible_trip_ids']:continue
                    ready=setup_s+move['duration_s']
                    if move['to_platform']==trip['origin'] and ready<=trip['departure_s']:
                        candidates.append((slot.get('access_obstructions',0),ready,slot_id,move['path_id']))
            if not candidates:
                raise FleetAssignmentError(f"Cannot assign {trip['id']}: no compatible reusable train or declared initial storage/positioning capacity",
                    dict(failed_trip=trip,vehicles=vehicles,initial_vehicles=initial,assignments=assignments))
            _,ready,slot_id,movement=min(candidates);used.add(slot_id)
            vehicle=f'V{len(vehicles)+1:04d}';previous=None
            initial.append(dict(vehicle_id=vehicle,slot_id=slot_id,vehicle_class=trip['vehicle_class']))
        assignments.append(dict(trip_id=trip['id'],vehicle_id=vehicle,previous_trip_id=previous,
            movement_id=movement,nominal_ready_s=ready,scheduled_departure_s=trip['departure_s'],
            scheduled_arrival_s=trip['arrival_s']))
        vehicles[vehicle]=dict(vehicle_class=trip['vehicle_class'],platform=trip['destination'],
            available_s=trip['arrival_s'],trip_id=trip['id'])
    if reuse_policy=='latest_local':
        _optimize_initial_slots(initial,assignments,{t['id']:t for t in trips},slots,setup_s)
    rule='earliest_available_compatible_vehicle' if reuse_policy=='earliest' else 'latest_local_compatible_vehicle'
    return dict(rule=rule,status='offline_research_assignment',
        fleet_size=len(vehicles),requested_trips=len(trips),assignments=assignments,initial_vehicles=initial,
        physical_feasibility_verified=False,
        execution_rule='Keep these vehicle links fixed; actual late arrivals and positioning delay subsequent departures')
