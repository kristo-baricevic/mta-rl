from pathlib import Path
import sys, math
import pytest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from physical_core import Motion, Route, Protection, Task, Engine

def segment(a,b,part='track',speed=10):
    return dict(part_id=part,from_m=a,to_m=b,length_m=abs(b-a),speed_cap_m_s=speed)

def test_motion_accelerates_brakes_and_stops_exactly():
    m=Motion([segment(100,200)],1,1)
    assert m.duration==pytest.approx(20)
    assert m.at(5)==pytest.approx((12.5,5))
    assert m.at(15)==pytest.approx((87.5,5))
    assert m.at(20)==pytest.approx((100,0))
    for step in [1,.5,.25]:
        for i in range(int(m.duration/step)+1):
            x,v=m.at(i*step)
            assert 0<=x<=100 and v*v<=2*(100-x)+1e-7

def test_occupied_exit_blocks_whole_move_and_rear_clearance_is_retained():
    p=Protection({'track':2000},{},length=150,margin=25)
    p.park('A','track',200);p.park('B','track',800)
    blocked=Route([segment(200,750)],p)
    assert not p.can_acquire('A',blocked.resources)
    p.remove('B')
    p.acquire('A',blocked.resources)
    assert p.owner[('cell','track',7)]=='A'
    p.release_except('A',blocked.remaining(150))
    assert p.owner[('cell','track',11)]=='A' # train centre=350, rear=275

def test_competing_requests_are_order_independent_and_no_teleport():
    def run(reverse=False):
        p=Protection({'a':1000,'b':1000},{'cross':{'parts':['a','b'],'mainline_intervals_m':{}}},length=20,margin=0)
        # Initial positions outside the conflict zone represented separately below.
        p.groups={'cross':{'parts':[],'mainline_intervals_m':{'a':[400,600],'b':[400,600]}}}
        e=Engine(p,0)
        programs={}
        for name,part in [('A','a'),('B','b')]:
            def program(part=part):
                yield Task('cross',[[dict(segments=[segment(100,900,part)],pause_before_s=0)]],0)
            programs[name]=program()
        for name in sorted(programs,reverse=reverse):e.add(name,programs[name],name.lower(),100)
        e.run(300)
        assert len(e.moves)==2
        first,second=e.moves
        # First train reaches x=610 (its rear clears x=600) at t=56.
        assert second['start_s']>=56
        assert e.positions['A']==('a',900) and e.positions['B']==('b',900)
        assert e.audit()['occupancy_errors']==[]
        return [(m['vehicle_id'],m['start_s'],m['end_s']) for m in e.moves]
    assert run()==run(True)

def test_turnback_preserves_vehicle_position_and_waits_before_reuse():
    p=Protection({'track':2000},{},length=150,margin=25)
    e=Engine(p,0)
    def program():
        yield Task('out',[[dict(segments=[segment(200,800)],pause_before_s=0)]],0)
        yield Task('back',[[dict(segments=[segment(800,200)],pause_before_s=120)]],0)
    e.add('A',program(),'track',200);e.run(1000)
    assert e.moves[1]['motion_start_s']>=e.moves[0]['end_s']+120
    assert e.positions=={'A':('track',200)}
    assert e.audit()['occupancy_errors']==[]
    for step in [1,.5,.25]:
        coverage=e.check_body_coverage(step)
        assert not coverage['unprotected_body_samples']
        assert not coverage['motion_bounds_errors']

def test_blocked_train_keeps_position_and_request_age():
    p=Protection({'track':2000},{},length=150,margin=25);e=Engine(p,0)
    def waiting():yield Task('waiting',[[dict(segments=[segment(200,800)],pause_before_s=0)]],0)
    def parked():
        if False:yield
    e.add('A',waiting(),'track',200);e.add('B',parked(),'track',800)
    e.run(10);assert not e.moves and e.positions['A']==('track',200)
    e.run(100);assert e.pending['A'][1]==0 and not e.moves

def test_myrtle_initial_trains_clear_turnback_before_monday_service():
    from run_physical_baseline import LBaseline
    sim=LBaseline()
    for v in ['L024','L025']:
        task=next(sim.program(v))
        assert task.earliest==sim.engine.now
        assert task.label.startswith('initial_myrtle_storage')

def test_yard_parking_beyond_branch_does_not_block_other_track_exit():
    parent='BMT-AY-19::part0';child='BMT-AY-20::part0'
    p=Protection({parent:600,child:600},{'branch':{'parts':[],'mainline_intervals_m':{parent:[290,310],child:[0,10]}}})
    p.park('A',child,200);p.park('B',parent,390)
    route=Route([segment(200,0,child),segment(300,100,parent)],p)
    assert p.can_acquire('A',route.resources)
    p.remove('B');p.park('B',parent,350)
    assert not p.can_acquire('A',route.resources)

def test_fleet_cannot_gain_a_vehicle_after_simulation_starts():
    e=Engine(Protection({'track':2000},{}),0)
    def parked():
        if False:yield
    e.add('A',parked(),'track',200);e.run(1)
    with pytest.raises(AssertionError):e.add('B',parked(),'track',800)

def test_preparation_does_not_lock_unoccupied_switches():
    p=Protection({'a':1000,'b':1000},{'cross':{'parts':[],'mainline_intervals_m':{'a':[400,600],'b':[400,600]}}},length=20,margin=0)
    e=Engine(p,0)
    def a():yield Task('preparing',[[dict(segments=[segment(100,900,'a')],pause_before_s=120)]],0)
    def b():yield Task('ready',[[dict(segments=[segment(100,900,'b')],pause_before_s=0)]],10)
    e.add('A',a(),'a',100);e.add('B',b(),'b',100);e.run(400)
    assert e.moves[0]['vehicle_id']=='B'
    assert e.moves[0]['motion_start_s']==10
    assert next(m for m in e.moves if m['vehicle_id']=='A')['motion_start_s']>=120


def test_separate_straight_tracks_can_run_but_crossover_blocks_both():
    group={'parts':['connector'],'mainline_intervals_m':{'a':[400,600],'b':[400,600]},'separate_parallel_tracks':True}
    p=Protection({'a':1000,'b':1000,'connector':100}, {'terminal':group},length=20,margin=0)
    a=Route([segment(100,900,'a')],p);b=Route([segment(100,900,'b')],p)
    crossing=Route([segment(100,500,'a'),segment(0,100,'connector'),segment(500,900,'b')],p)
    p.acquire('A',a.resources)
    assert p.can_acquire('B',b.resources)
    assert not p.can_acquire('C',crossing.resources)
    p.remove('A');p.acquire('B',b.resources)
    assert not p.can_acquire('C',crossing.resources)
    p.remove('B');p.acquire('C',crossing.resources)
    assert not p.can_acquire('A',a.resources)
    assert not p.can_acquire('B',b.resources)


def test_yard_connector_does_not_lock_unconnected_parallel_mainline():
    group={'parts':['yard_link'],'mainline_intervals_m':{'a':[400,600],'b':[400,600]},
           'separate_parallel_tracks':True,'connector_lanes':{'yard_link':['b']}}
    p=Protection({'a':1000,'b':1000,'yard_link':100},{'terminal':group},length=20,margin=0)
    yard=p.interval_resources('yard_link',0,100)
    p.acquire('yard_train',yard)
    assert p.can_acquire('straight_a',Route([segment(100,900,'a')],p).resources)
    assert not p.can_acquire('straight_b',Route([segment(100,900,'b')],p).resources)


@pytest.mark.parametrize('name,preparation',[('east105_position_from_berth1',10),('putin_15_canarsie',120)])
def test_empty_positioning_does_not_subtract_preparation_twice(name,preparation):
    from run_physical_baseline import LBaseline
    sim=LBaseline()
    first=sim.paths[name]['phases'][0]['segments'][0]
    departure=sim.engine.now+3600
    def program():
        yield from sim.move(name,sim.putin_time([name],departure,preparation))
    sim.engine.add('fixture',program(),first['part_id'],first['from_m'])
    sim.engine.run(departure)
    # Preparation occurs while waiting at the terminal. Arrive with the
    # declared stop/preparation plus 30-second positioning allowance.
    assert sim.engine.moves[-1]['end_s']==pytest.approx(departure-preparation-30,abs=1e-5)


def test_l_geometry_scopes_yard_links_and_crossover_conflicts():
    from run_physical_baseline import LBaseline,Q1,Q2
    sim=LBaseline();g=sim.engine.p.groups['canarsie_throat']
    assert g['connector_lanes']['BMT-AY-Q821A_Q821B::part0']==[Q2]
    assert set(g['connector_lanes']['BMT-Q-Q841A_Q841B_N138::part0'])=={Q1,Q2}

def test_parallel_motion_remains_protected_at_fine_sampling():
    p=Protection({'a':1000,'b':1000}, {'terminal':{
        'parts':[], 'mainline_intervals_m':{'a':[400,600],'b':[400,600]},
        'separate_parallel_tracks':True}},length=20,margin=0)
    e=Engine(p,0)
    def program(part):yield Task('straight',[[dict(segments=[segment(100,900,part)])]],0)
    e.add('A',program('a'),'a',100);e.add('B',program('b'),'b',100);e.run(200)
    assert [m['start_s'] for m in e.moves]==[0,0]
    assert not e.audit()['occupancy_errors']
    for step in [1,.5,.25]:assert not e.check_body_coverage(step)['unprotected_body_samples']


def test_final_myrtle_trip_requires_physical_trip_to_storage():
    from run_physical_baseline import LBaseline
    sim=LBaseline()
    task=next(sim.store_after_last_trip('L018','L17',None))
    assert task.label=='myrtle_continue_empty_to_canarsie'
    start=task.alternatives[0][0]['segments'][0]
    assert start['from_m']==pytest.approx(sim.platforms['L17S']['centre_m'])


def test_final_eight_av_storage_leaves_room_for_late_arrivals():
    from run_physical_baseline import LBaseline
    sim=LBaseline()
    sim.records={} # Other arrivals have not completed, even if their scheduled time passed.
    task=next(sim.store_after_last_trip('L015','L01',1))
    assert task.label=='8av_depart_berth1'
    assert 'L015' not in sim.final_8av_keep

def test_final_parking_falls_back_only_when_all_storage_is_permanently_full():
    p=Protection({'track':2000},{},length=20,margin=0);e=Engine(p,0)
    def parked():
        if False:yield
    def final():
        yield Task('park',[[dict(segments=[segment(100,800)])]],0,
                   allow_terminal_storage_fallback=True)
    e.add('stored',parked(),'track',800);e.add('arriving',final(),'track',100)
    e.run(100)
    assert e.completed=={'stored','arriving'}
    assert e.positions['arriving']==('track',100)
    assert not e.moves


def test_final_parking_waits_for_a_temporary_occupant_to_leave():
    p=Protection({'track':2000},{},length=20,margin=0);e=Engine(p,0)
    def departing():
        yield Task('leave',[[dict(segments=[segment(800,1400)])]],200)
    def parking():
        yield Task('park',[[dict(segments=[segment(100,800)])]],0,
                   allow_terminal_storage_fallback=True)
    e.add('B',departing(),'track',800);e.add('A',parking(),'track',100)
    e.run(150)
    assert 'A' not in e.completed and e.positions['A']==('track',100)
    e.run(500)
    assert e.positions['A']==('track',800) and 'A' in e.completed
    assert not e.audit()['occupancy_errors']
