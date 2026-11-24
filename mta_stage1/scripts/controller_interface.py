"""Immutable public observations/actions for baseline speed controllers.

Controllers select speed fractions for prescribed path options; protection and
platform allocation remain in the simulator. No simulator objects are exposed.
"""
from dataclasses import dataclass
from typing import Protocol

@dataclass(frozen=True)
class SpeedOption:
    fraction:float
    travel_s:float

@dataclass(frozen=True)
class PathObservation:
    speeds:tuple[SpeedOption,...]
    pace_to_target:bool

@dataclass(frozen=True)
class TrainObservation:
    vehicle_id:str
    movement_id:str
    part_id:str
    position_m:float
    earliest_departure_s:float
    target_arrival_s:float|None
    paths:tuple[PathObservation,...]

@dataclass(frozen=True)
class DecisionBatch:
    decision_id:tuple[int,int]
    time_s:float
    trains:tuple[TrainObservation,...]

@dataclass(frozen=True)
class VehicleAction:
    vehicle_id:str
    speed_fractions:tuple[float,...]

@dataclass(frozen=True)
class ActionBatch:
    decision_id:tuple[int,int]
    actions:tuple[VehicleAction,...]

class ControlMethod(Protocol):
    def act(self,batch:DecisionBatch)->ActionBatch:...

class FollowTimetable:
    def act(self,batch:DecisionBatch)->ActionBatch:
        actions=[]
        for train in batch.trains:
            fractions=[]
            for path in train.paths:
                fraction=1.
                if path.pace_to_target and train.target_arrival_s is not None:
                    for option in path.speeds:
                        if batch.time_s+option.travel_s<=train.target_arrival_s+1e-8:
                            fraction=option.fraction;break
                fractions.append(fraction)
            actions.append(VehicleAction(train.vehicle_id,tuple(fractions)))
        return ActionBatch(batch.decision_id,tuple(actions))

class DepartWhenAllowed:
    def act(self,batch:DecisionBatch)->ActionBatch:
        return ActionBatch(batch.decision_id,tuple(VehicleAction(t.vehicle_id,tuple(1. for _ in t.paths)) for t in batch.trains))
