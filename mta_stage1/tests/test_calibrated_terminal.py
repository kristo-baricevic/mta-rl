from pathlib import Path
import sys,copy
import pytest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from run_physical_baseline import LBaseline
from physical_core import Motion

def test_calibration_keeps_geometry_and_full_train_speed_clearance():
    from calibrated_terminal import calibrate_paths
    sim=LBaseline();original=copy.deepcopy(sim.paths)
    paths=calibrate_paths(sim.paths,dict(crossover_speed_mph=20,train_length_m=150,terminal_preparation_s=120))
    assert sim.paths==original
    for name,p in paths.items():
        for a,b in zip(p['phases'],original[name]['phases']):
            assert sum(s['length_m'] for s in a['segments'])==pytest.approx(sum(s['length_m'] for s in b['segments']))
            assert (a['segments'][0]['part_id'],a['segments'][0]['from_m'])==(b['segments'][0]['part_id'],b['segments'][0]['from_m'])
            assert a['segments'][-1]['to_m']==pytest.approx(b['segments'][-1]['to_m'])
    approach=paths['8av_arrive_berth1']['phases'][0]['segments']
    restricted=sum(s['length_m'] for s in approach if s['speed_cap_m_s']<20)
    assert restricted==pytest.approx(71.01483021083709+150)
    # Calibration targets near-perfect timing, not a fitted fractional speed
    # that hides the remaining 0.19-second numerical timetable difference.
    assert Motion(approach).duration<=61
    for p in paths.values():
        for ph in p['phases']:
            for s in ph['segments']:
                if s['part_id'].startswith('BMT-AY-'):assert s['speed_cap_m_s']<=5

def test_calibration_changes_terminal_preparation_without_changing_yard_reversals():
    from calibrated_terminal import calibrate_paths
    sim=LBaseline()
    paths=calibrate_paths(sim.paths,dict(crossover_speed_mph=20,train_length_m=150,terminal_preparation_s=90))
    assert paths['8av_depart_berth1']['phases'][0]['pause_before_s']==90
    assert paths['myrtle_reverse']['phases'][1]['pause_before_s']==120
    for slot in sim.slots:
        for name in slot['entry_movement_ids']:
            assert paths[name]['phases'][0]['pause_before_s']==90
            assert paths[name]['phases'][1]['pause_before_s']==60
    for name in [s['exit_to_canarsie'] for s in sim.slots]:
        assert [p['pause_before_s'] for p in paths[name]['phases']]==[p['pause_before_s'] for p in sim.paths[name]['phases']]


def test_empty_return_uses_free_canarsie_platform_and_keeps_actual_berth():
    sim=LBaseline('calibrated_service');e=sim.engine;t=e.now
    def stationary():
        yield from ()
    occupied=sim.paths['canarsie_arrive_berth1']['phases'][-1]['segments'][-1]
    start=sim.paths['myrtle_continue_empty_to_canarsie']['phases'][0]['segments'][0]
    results=[]
    def returning():
        result=yield from sim.move('myrtle_continue_empty_to_canarsie',t)
        results.append(result)
    e.add('occupied',stationary(),occupied['part_id'],occupied['to_m'])
    e.add('returning',returning(),start['part_id'],start['from_m'])
    e.run(t+4000)
    assert results and results[0]['choice']==1
    endpoint=sim.paths['canarsie_arrive_berth2']['phases'][-1]['segments'][-1]
    assert e.positions['returning']==pytest.approx((endpoint['part_id'],endpoint['to_m']))
    assert not e.audit()['occupancy_errors']
    assert not e.check_body_coverage(.5)['unprotected_body_samples']


def test_terminal_approach_clears_switch_at_full_speed_then_waits_for_departure():
    from physical_core import Task
    sim=LBaseline('calibrated_service');e=sim.engine;t=e.now
    phases=copy.deepcopy(sim.paths['8av_arrive_berth1']['phases'])
    start=phases[0]['segments'][0];travel=Motion(phases[0]['segments']).duration
    def train():
        yield Task('arrival',[phases],t,target=t+180,pace_to_target=False)
        departure=copy.deepcopy(sim.paths['8av_depart_berth1']['phases'])
        yield Task('departure',[departure],t+300)
    e.add('train',train(),start['part_id'],start['from_m']);e.run(t+600)
    assert e.moves[0]['end_s']==pytest.approx(t+travel)
    assert e.moves[1]['motion_start_s']>=t+300
    assert not e.audit()['occupancy_errors']
    assert not e.check_body_coverage(.5)['unprotected_body_samples']


def test_local_terminal_locks_cover_contacts_and_crossing_connectors():
    from physical_core import Route
    sim=LBaseline('calibrated_service');p=sim.engine.p
    for terminal in ['8av_throat','canarsie_throat']:
        original=sim.rules['switch_conflict_groups'][terminal]
        connectors=original['parts']
        resources={c:p.interval_resources(c,0,sim.parts[c]['length_m']) for c in connectors}
        for c in connectors:
            line=sim.geometry[c]
            for lane in original['mainline_intervals_m']:
                for point in [line.interpolate(0),line.interpolate(line.length)]:
                    if point.distance(sim.geometry[lane])*1200/3937<=.25:
                        at=sim.geometry[lane].project(point)*1200/3937
                        assert resources[c]&p.parked(lane,at)
            for other in connectors:
                if c!=other and line.distance(sim.geometry[other])*1200/3937<=.25:
                    assert resources[c]&resources[other]
    # An approach using the physical crossing cannot be released into a train
    # stopped on that crossing, regardless of the published departure time.
    phases=copy.deepcopy(sim.paths['8av_arrive_berth1']['phases'])
    connector=next(x for x in phases[0]['segments'] if x['part_id'] not in sim.engine.rolling.parts)
    route=Route(phases[0]['segments'],p)
    p.acquire('obstacle',p.interval_resources(connector['part_id'],0,sim.parts[connector['part_id']]['length_m']))
    assert not p.can_acquire('arrival',route.resources)


def test_due_departure_precedes_conflicting_arrival_without_skipping_protection():
    from physical_core import Task
    sim=LBaseline('calibrated_service');e=sim.engine;t=e.now
    arrivals=[copy.deepcopy(sim.paths[f'canarsie_arrive_berth{b}']['phases']) for b in [1,2]]
    departing=copy.deepcopy(sim.paths['canarsie_depart_berth1']['phases']);departing[0]['pause_before_s']=0
    def arrival():yield Task('service:arrival:22',arrivals,t,target=t+150,pace_to_target=False)
    def departure():yield Task('service:departure:0',[departing],t+20,pace_to_target=False)
    a=arrivals[0][0]['segments'][0];d=departing[0]['segments'][0]
    e.add('arrival',arrival(),a['part_id'],a['from_m'])
    e.add('departure',departure(),d['part_id'],d['from_m'])
    e.run(t+400)
    rows={m['label']:m for m in e.moves}
    assert rows['service:departure:0']['motion_start_s']==pytest.approx(t+20)
    assert rows['service:arrival:22']['start_s']>=t+20
    assert any(r['reason']=='passenger_departure_before_conflicting_move' for r in e.coordinator.deferrals.values())
    assert not e.audit()['occupancy_errors']
    assert not e.check_body_coverage(.25)['unprotected_body_samples']


def test_empty_return_does_not_take_imminent_yard_returns_platform():
    from physical_core import Task
    sim=LBaseline('calibrated_service');e=sim.engine;t=e.now;slot=sim.slots[0]
    name=slot['exit_to_canarsie'];yard_start=sim.paths[name]['phases'][0]['segments'][0]
    e.add('yard',sim.move(name,t+80,vehicle='yard'),yard_start['part_id'],yard_start['from_m'])
    departure=copy.deepcopy(sim.paths['canarsie_depart_berth1']['phases']);departure[0]['pause_before_s']=0
    def passenger():yield Task('service:passenger:0',[departure],t+200,pace_to_target=False)
    a=departure[0]['segments'][0];e.add('passenger',passenger(),a['part_id'],a['from_m'])
    arrivals=[copy.deepcopy(sim.paths[f'canarsie_arrive_berth{b}']['phases']) for b in [1,2]]
    def empty():yield Task('myrtle_continue_empty_to_canarsie',arrivals,t)
    a=arrivals[0][0]['segments'][0];e.add('empty',empty(),a['part_id'],a['from_m'])
    e.run(t+700)
    stage=next(m for m in e.moves if m['label']==name+':stage')
    assert stage['start_s']==pytest.approx(t+80)
    assert next(m for m in e.moves if m['vehicle_id']=='empty')['choice']==0
    assert any(r['reason']=='keep_platform_for_imminent_yard_return' for r in e.coordinator.deferrals.values())
    assert not e.audit()['occupancy_errors']
    assert not e.check_body_coverage(.25)['unprotected_body_samples']
