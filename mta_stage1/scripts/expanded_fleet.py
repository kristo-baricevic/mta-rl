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


def assign_fleet(trips,initial_slots,transitions,*,setup_s):
    def valid(x):return type(x) in (int,float) and math.isfinite(x) and x>=0
    if not valid(setup_s):raise ValueError('Invalid setup time')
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
                    eligible.append((0 if move.get('local_terminal',state['platform']==trip['origin']) else 1,
                                     ready,vehicle,move['path_id']))
        if eligible:
            _,ready,vehicle,movement=min(eligible)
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
                        candidates.append((ready,slot_id,move['path_id']))
            if not candidates:
                raise FleetAssignmentError(f"Cannot assign {trip['id']}: no compatible reusable train or declared initial storage/positioning capacity",
                    dict(failed_trip=trip,vehicles=vehicles,initial_vehicles=initial,assignments=assignments))
            ready,slot_id,movement=min(candidates);used.add(slot_id)
            vehicle=f'V{len(vehicles)+1:04d}';previous=None
            initial.append(dict(vehicle_id=vehicle,slot_id=slot_id,vehicle_class=trip['vehicle_class']))
        assignments.append(dict(trip_id=trip['id'],vehicle_id=vehicle,previous_trip_id=previous,
            movement_id=movement,nominal_ready_s=ready,scheduled_departure_s=trip['departure_s'],
            scheduled_arrival_s=trip['arrival_s']))
        vehicles[vehicle]=dict(vehicle_class=trip['vehicle_class'],platform=trip['destination'],
            available_s=trip['arrival_s'],trip_id=trip['id'])
    return dict(rule='earliest_available_compatible_vehicle',status='offline_research_assignment',
        fleet_size=len(vehicles),requested_trips=len(trips),assignments=assignments,initial_vehicles=initial,
        physical_feasibility_verified=False,
        execution_rule='Keep these vehicle links fixed; actual late arrivals and positioning delay subsequent departures')
