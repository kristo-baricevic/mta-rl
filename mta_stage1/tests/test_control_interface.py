import sys,copy
from pathlib import Path
import pytest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from physical_core import Engine,Protection,Task
from controller_interface import FollowTimetable,DepartWhenAllowed,ActionBatch,VehicleAction
from rail_environment import RailEnvironment

class Toy:
    def __init__(self):
        self.engine=Engine(Protection({'track':3000},{},length=150,margin=25,cell=25),0,rolling_parts={'track'})
        self.cutoff=400
    def initialize(self):
        def train():
            for i,(a,b,target,departure) in enumerate([(500,1500,150,0),(1500,2500,350,200)]):
                yield Task(f'service:toy:{i}',[[dict(segments=[dict(part_id='track',from_m=a,to_m=b,length_m=b-a,speed_cap_m_s=20)],pause_before_s=0)]],departure,target)
        self.engine.add('train',train(),'track',500)

def env():return RailEnvironment(simulator_factory=Toy)

def test_controllers_change_travel_not_scheduled_departure():
    results=[]
    for controller in [FollowTimetable(),DepartWhenAllowed()]:
        e=env();batch=e.reset()
        while not e.done:batch=e.step(controller.act(batch)).decisions
        results.append(e.sim.engine.moves)
        assert not e.sim.engine.audit()['occupancy_errors']
        assert not e.sim.engine.check_body_coverage(.25)['unprotected_body_samples']
    assert results[0][0]['end_s']==110
    assert results[1][0]['end_s']==70
    assert results[0][1]['motion_start_s']==results[1][1]['motion_start_s']==200

@pytest.mark.parametrize('fractions',[(),(2.,),(float('nan'),),(True,)])
def test_invalid_actions_do_not_mutate_simulation(fractions):
    e=env();batch=e.reset();before=(e.sim.engine.now,list(e.sim.engine.moves))
    with pytest.raises(ValueError):e.step(ActionBatch(batch.decision_id,(VehicleAction('train',fractions),)))
    assert (e.sim.engine.now,e.sim.engine.moves)==before

def test_missing_extra_duplicate_and_stale_actions_are_rejected():
    e=env();batch=e.reset();action=FollowTimetable().act(batch)
    for requests in [(),action.actions*2,(VehicleAction('other',(1.,)),)]:
        with pytest.raises(ValueError):e.step(ActionBatch(batch.decision_id,requests))
    result=e.step(action)
    with pytest.raises(ValueError):e.step(action)
    e.reset()
    with pytest.raises(ValueError):e.step(action)

def test_reset_recreates_fleet_and_repeats_results():
    e=env();e.reset();e.run(FollowTimetable());first=copy.deepcopy(e.sim.engine.moves)
    e.reset();assert len(e.sim.engine.positions)==1 and not e.sim.engine.moves
    e.run(FollowTimetable());assert e.sim.engine.moves==first
    with pytest.raises(RuntimeError):e.step(FollowTimetable().act(e.decisions()))

def test_native_step_matches_existing_engine_run_exactly():
    reference=Toy();reference.initialize();reference.engine.run(reference.cutoff)
    e=env();e.reset();e.run(FollowTimetable())
    assert e.sim.engine.moves==reference.engine.moves
    assert e.sim.engine.waits==reference.engine.waits
    assert e.sim.engine.p.intervals==reference.engine.p.intervals


def test_observations_are_immutable_and_actions_do_not_control_routes():
    from dataclasses import FrozenInstanceError
    e=env();batch=e.reset()
    with pytest.raises(FrozenInstanceError):batch.trains[0].position_m=900
    with pytest.raises(FrozenInstanceError):batch.trains[0].paths[0].speeds[0].fraction=2
    assert not hasattr(batch.trains[0],'engine')
    assert not hasattr(VehicleAction('train',(1.,)),'route')

class PairToy(Toy):
    def initialize(self):
        def train(vehicle,a,b):
            yield Task('service:'+vehicle+':0',[[dict(segments=[dict(part_id='track',from_m=a,to_m=b,length_m=b-a,speed_cap_m_s=20)],pause_before_s=0)]],0,180)
        self.engine.add('front',train('front',1200,2700),'track',1200)
        self.engine.add('rear',train('rear',500,2200),'track',500)

def test_action_order_does_not_change_conflict_resolution():
    records=[]
    for reverse in [False,True]:
        e=RailEnvironment(simulator_factory=PairToy);batch=e.reset()
        assert [t.vehicle_id for t in batch.trains]==['front','rear']
        while not e.done:
            actions=DepartWhenAllowed().act(batch)
            if reverse:actions=ActionBatch(actions.decision_id,tuple(reversed(actions.actions)))
            batch=e.step(actions).decisions
        assert not e.sim.engine.audit()['occupancy_errors']
        assert not e.sim.engine.check_body_coverage(.25)['unprotected_body_samples']
        records.append(e.sim.engine.moves)
    assert records[0]==records[1]

def test_maximum_speed_request_does_not_bypass_unexpected_stop():
    e=RailEnvironment(simulator_factory=PairToy);e.reset()
    e.sim.engine.event(10,0,'emergency_stop','front',dict(instant=True))
    e.run(DepartWhenAllowed())
    assert not e.sim.engine.audit()['occupancy_errors']
    assert not e.sim.engine.check_body_coverage(.25)['unprotected_body_samples']
    assert e.sim.engine.rolling.report()['minimum_stopping_slack_m']>=-1e-6

def test_export_requires_completion_and_refuses_existing_directory(tmp_path):
    e=env();e.reset()
    with pytest.raises(RuntimeError):e.export(tmp_path/'unfinished')
    assert not (tmp_path/'unfinished').exists()
    e.run(FollowTimetable())
    with pytest.raises(FileExistsError):e.export(tmp_path)

def test_cutoff_dispatch_is_preserved():
    class Cutoff(Toy):
        def initialize(self):
            def train():
                yield Task('service:cutoff:0',[[dict(segments=[dict(part_id='track',from_m=500,to_m=1500,length_m=1000,speed_cap_m_s=20)],pause_before_s=0)]],400,550)
            self.engine.add('train',train(),'track',500)
    reference=Cutoff();reference.initialize();reference.engine.run(400)
    e=RailEnvironment(simulator_factory=Cutoff);e.reset();e.run(FollowTimetable())
    assert list(e.sim.engine.rolling.states)==list(reference.engine.rolling.states)==['train']
    assert e.sim.engine.rolling.states['train']['cap']==reference.engine.rolling.states['train']['cap']
    assert not e.sim.engine.pending
