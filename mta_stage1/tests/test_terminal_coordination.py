import copy
import sys
from pathlib import Path
import pytest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from run_physical_baseline import LBaseline
from physical_core import Task

def setup_exit(departure=200,competing_arrival=False):
    sim=LBaseline();e=sim.engine;t=e.now;slot=sim.slots[0]
    name=slot['exit_to_canarsie']
    def yard():
        yield from sim.move(name,t,vehicle='yard')
    def departing():
        phases=copy.deepcopy(sim.paths['canarsie_depart_berth2']['phases'])
        phases[0]['pause_before_s']=0
        yield Task('service:fixture:0',[phases],t+departure)
        yield Task('service:fixture:1',[[dict(segments=[sim.normal('L28N','L27N')])]],e.now+10)
    start=sim.paths[name]['phases'][0]['segments'][0]
    end=sim.paths[name]['phases'][-1]['segments'][-1]
    e.add('yard',yard(),start['part_id'],start['from_m'])
    e.add('departing',departing(),end['part_id'],end['to_m'])
    if competing_arrival:
        phases=copy.deepcopy(sim.paths['canarsie_arrive_berth2']['phases'])
        first=phases[0]['segments'][0]
        def arrival():yield Task('service:arrival:22',[phases],t+130)
        e.add('arrival',arrival(),first['part_id'],first['from_m'])
    return sim,t,name

def test_yard_train_stages_before_occupied_platform_is_clear():
    sim,t,name=setup_exit();e=sim.engine
    e.run(t+125)
    assert [m['label'] for m in e.moves]==[name+':stage']
    assert 'yard' in e.coordinator.claims
    e.run(t+800)
    moves={m['label']:m for m in e.moves}
    assert moves[name+':platform']['start_s']>=moves[name+':stage']['end_s']+60
    assert sim.empty[0]['start_s']==moves[name+':stage']['start_s']
    assert not e.coordinator.claims
    assert not e.audit()['occupancy_errors']
    assert not e.check_body_coverage(.25)['unprotected_body_samples']

def test_claim_prevents_another_arrival_taking_the_promised_platform():
    sim,t,name=setup_exit(competing_arrival=True);e=sim.engine
    e.run(t+800)
    assert 'arrival' in e.pending
    assert 'yard' in e.completed
    assert not any(m['label']=='service:arrival:22' for m in e.moves)
    assert not e.coordinator.claims
    assert not e.check_body_coverage(.25)['unprotected_body_samples']

def test_far_future_departure_does_not_fill_yard_access_track_early():
    sim,t,name=setup_exit(departure=1000);e=sim.engine
    e.run(t+200)
    assert not e.moves
    assert not e.coordinator.claims
    e.run(t+850)
    stage=next(m for m in e.moves if m['label']==name+':stage')
    assert t+200<stage['start_s']<t+850

def test_occupant_needing_yard_does_not_create_opposing_yard_moves():
    sim,t,name=setup_exit();e=sim.engine
    task,age=e.pending['departing']
    task.label='park_canarsie'
    task.alternatives=[copy.deepcopy(sim.paths[sim.slots[1]['entry_movement_ids'][1]]['phases'])]
    from physical_core import Route
    e.pending_routes['departing']=[[Route(p['segments'],e.p) for p in task.alternatives[0]]]
    e.run(t+125)
    assert not e.moves
    assert not e.coordinator.claims

def test_delayed_departure_keeps_staged_train_behind_physical_protection():
    sim,t,name=setup_exit();e=sim.engine
    def obstacle():
        yield Task('clear_northbound',[[dict(segments=[sim.normal('L28N','L26N')])]],t+400)
    platform=sim.platforms['L28N']
    e.add('obstacle',obstacle(),platform['physical_route_id']+'::part0',platform['centre_m'])
    e.run(t+300)
    assert 'yard' in e.coordinator.claims
    assert not any(m['label']==name+':platform' for m in e.moves)
    assert e.positions['yard'][0]=='BMT-AY-Y3::part0'
    e.run(t+1200)
    assert 'yard' in e.completed and not e.coordinator.claims
    assert not e.audit()['occupancy_errors']
    assert not e.check_body_coverage(.25)['unprotected_body_samples']

def test_two_yard_exits_complete_without_competing_platform_claims():
    sim=LBaseline();e=sim.engine;t=e.now
    def program(vehicle,slot):
        yield from sim.move(slot['exit_to_canarsie'],t,vehicle=vehicle)
        phases=copy.deepcopy(sim.paths['canarsie_depart_berth2']['phases'])
        phases[0]['pause_before_s']=0
        yield Task('service:'+vehicle+':0',[phases],e.now+120)
        # The two trains finish at distinct positions beyond the terminal.
        target='L26N' if vehicle=='yard1' else 'L27N'
        yield Task('clear_'+vehicle,[[dict(segments=[sim.normal('L28N',target)])]],e.now+10)
    for vehicle,slot in zip(['yard1','yard2'],sim.slots[:2]):
        start=sim.paths[slot['exit_to_canarsie']]['phases'][0]['segments'][0]
        e.add(vehicle,program(vehicle,slot),start['part_id'],start['from_m'])
    e.run(t+1800)
    assert e.completed=={'yard1','yard2'}
    assert not e.coordinator.claims
    a,b=e.coordinator.history
    assert b['stage_start_s']>=a['platform_arrival_s']
    assert not e.audit()['occupancy_errors']
    assert not e.check_body_coverage(.25)['unprotected_body_samples']

def test_coordinator_disabled_preserves_single_reserved_yard_movement():
    sim=LBaseline(coordinate_terminals=False);e=sim.engine;t=e.now;slot=sim.slots[0]
    name=slot['exit_to_canarsie'];start=sim.paths[name]['phases'][0]['segments'][0]
    e.add('yard',sim.move(name,t,vehicle='yard'),start['part_id'],start['from_m'])
    e.run(t+1000)
    assert [m['label'] for m in e.moves]==[name]
    assert e.coordinator is None
