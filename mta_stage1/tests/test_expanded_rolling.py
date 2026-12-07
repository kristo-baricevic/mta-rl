import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from physical_core import Engine,Protection,Task
from expanded_rolling import ExpandedRolling
import pytest


def segment(part,a,b,cap):return dict(part_id=part,from_m=a,to_m=b,length_m=abs(b-a),speed_cap_m_s=cap)


@pytest.mark.parametrize('unrelated_event', [None, .37])
@pytest.mark.parametrize('start', [0.,1794721620.])
def test_clear_track_arrival_is_not_rounded_by_unrelated_events(unrelated_event,start):
    p=Protection({'a':1000},{},length=100)
    e=Engine(p,start,rolling_parts={'a'})
    e.rolling=ExpandedRolling(e,{'a'},{'train'})
    segments=[segment('a',100,900,17)]
    expected=start+e.motion_for('train',segments).duration
    arrivals=[]
    def program():
        result=yield Task('service:test:0',[[dict(segments=segments)]],0,pace_to_target=False)
        arrivals.append((e.now,result['end_s']))
    e.add('train',program(),'a',100)
    if unrelated_event is not None:e.event(start+unrelated_event,2,'wake','unrelated',None)
    assert e.rolling.completion_interval(0)==0
    e.run(start+100)
    assert arrivals[0]==pytest.approx((expected,expected),abs=2e-6,rel=0)


def test_following_across_geometry_seams_and_speed_changes_with_emergency_stop():
    groups={'join':dict(parts=[],mainline_intervals_m={'a':[990,1000],'b':[0,10]})}
    p=Protection({'a':1000,'b':1500},groups,length=100,margin=25)
    e=Engine(p,0,rolling_parts={'a','b'})
    e.rolling=ExpandedRolling(e,{'a','b'},{'front','back'})
    def program(start):
        yield Task('service:test:0',[[dict(segments=[segment('a',start,1000,20),segment('b',0,300,4),
                                                    segment('b',300,1400,20)])]],0)
    e.add('front',program(700),'a',700);e.add('back',program(300),'a',300)
    e.run(12)
    e.rolling.stop('front',instant=True)
    e.run(80)
    assert e.rolling.states['back']['speed']==0
    assert e.rolling.minimum_slack>=-1e-4
    assert not e.audit()['occupancy_errors']
    assert not e.check_body_coverage(step=.5)['unprotected_body_samples']
    assert not e.rolling.speed_errors


def test_long_route_starts_while_a_distant_section_is_occupied():
    p=Protection({'a':5000},{},length=100,margin=25)
    e=Engine(p,0,rolling_parts={'a'});e.rolling=ExpandedRolling(e,{'a'},{'train'})
    p.park('far','a',4000)
    def program():yield Task('empty',[[dict(segments=[segment('a',100,2000,20),segment('a',2000,4900,10)])]],0)
    e.add('train',program(),'a',100);e.run(20)
    assert e.positions['train'][1]>200
    assert not e.audit()['occupancy_errors']


def test_a_complete_multisegment_trip_releases_its_junction():
    groups={'join':dict(parts=[],mainline_intervals_m={'a':[990,1000],'b':[0,10]})}
    p=Protection({'a':1000,'b':1000},groups,length=100,margin=25)
    e=Engine(p,0,rolling_parts={'a','b'});e.rolling=ExpandedRolling(e,{'a','b'},{'train'})
    def program():yield Task('service:trip:0',[[dict(segments=[segment('a',200,1000,20),segment('b',0,900,4)])]],0)
    e.add('train',program(),'a',200);e.run(500)
    assert e.positions['train']==('b',900)
    assert 'train' in e.completed
    assert ('switch','join') not in p.owner
    assert not e.check_body_coverage(step=1)['unprotected_body_samples']


def test_train_waits_before_a_junction_whose_exit_is_blocked():
    groups={'join':dict(parts=[],mainline_intervals_m={'a':[700,710],'b':[0,10]})}
    p=Protection({'a':1000,'b':1000},groups,length=100,margin=25)
    p.park('parked','b',100)
    e=Engine(p,0,rolling_parts={'a','b'});e.rolling=ExpandedRolling(e,{'a','b'},{'train'})
    def program():yield Task('service:trip:0',[[dict(segments=[segment('a',200,700,20),segment('b',0,900,4)])]],0)
    e.add('train',program(),'a',200);e.run(100)
    assert e.positions['train'][0]=='a'
    assert e.positions['train'][1]+50<=700+1e-5
    assert e.rolling.states['train']['speed']==0


def test_adjacent_junctions_need_a_clear_exit_beyond_the_whole_ladder():
    groups={'one':dict(parts=[],mainline_intervals_m={'a':[700,710],'b':[0,10]}),
            'two':dict(parts=[],mainline_intervals_m={'b':[90,100],'c':[0,10]})}
    p=Protection({'a':1000,'b':100,'c':1000},groups,length=100,margin=25)
    p.park('parked','c',100)
    e=Engine(p,0,rolling_parts={'a','b','c'});e.rolling=ExpandedRolling(e,{'a','b','c'},{'train'})
    def program():yield Task('service:trip:0',[[dict(segments=[segment('a',200,700,20),segment('b',0,100,4),segment('c',0,900,4)])]],0)
    e.add('train',program(),'a',200);e.run(150)
    assert e.positions['train'][0]=='a'
    assert e.positions['train'][1]+50<=700+1e-5


def test_exactly_spaced_stationary_trains_wait_without_claiming_the_touching_cell():
    p=Protection({'a':1000},{},length=100,margin=25,
                 cell_boundaries={'a':sorted(set(range(0,1001,25))|{162.5})},path_local_margin=True)
    p.park('parked','a',225)
    e=Engine(p,0,rolling_parts={'a'});e.rolling=ExpandedRolling(e,{'a'},{'train'})
    def program():yield Task('empty',[[dict(segments=[segment('a',100,900,4)])]],0)
    e.add('train',program(),'a',100);held=set(p.held['train']);e.run(30)
    assert e.positions['train']==('a',100)
    assert p.held['train']==held
    p.remove('parked');e.run(400)
    assert 'train' in e.completed
    assert not e.check_body_coverage(step=.5)['unprotected_body_samples']


def test_stationary_reversal_at_edge_of_junction_waits_for_clear_exit():
    p=Protection({'a':1500},{'join':dict(parts=[],mainline_intervals_m={'a':[700,710]})},length=100)
    p.park('other','a',820)
    e=Engine(p,0,rolling_parts={'a'});e.rolling=ExpandedRolling(e,{'a'},{'train'})
    def program():yield Task('empty',[[dict(segments=[segment('a',655,1300,4)])]],0)
    e.add('train',program(),'a',655);held=set(p.held['train']);e.run(20)
    assert e.positions['train']==('a',655) and p.held['train']==held
    p.remove('other');e.run(300)
    assert 'train' in e.completed
    assert not e.check_body_coverage()['unprotected_body_samples']


def test_stationary_train_before_occupied_nearby_crossover_keeps_parked_protection():
    groups={'xover':dict(parts=['xover'],mainline_intervals_m={'a':[530,550],'b':[530,550]},
                         separate_parallel_tracks=True,connector_lanes={'xover':['a','b']})}
    p=Protection({'a':1000,'b':1000,'xover':80},groups,length=180,margin=25,path_local_margin={'train'})
    p.park('other','b',540)
    e=Engine(p,0,rolling_parts={'a','b','xover'})
    e.rolling=ExpandedRolling(e,{'a','b','xover'},{'train'})
    # Train is parked at a@460 (half_len=90m), only 70m before crossover at a@530.
    def program():
        yield Task('service:t:0',[[dict(segments=[
            segment('a',460,530,4),segment('xover',0,80,4),segment('b',550,900,10)
        ])]],0)
    e.add('train',program(),'a',460)
    held=set(p.held['train'])
    e.run(20)
    assert e.positions['train']==('a',460)
    assert p.held['train']==held
    p.remove('other');e.run(300)
    assert 'train' in e.completed
    assert not e.audit()['occupancy_errors']
    assert not e.check_body_coverage()['unprotected_body_samples']


def test_converging_arrival_waits_for_parked_end_cells_behind_merge_switch():
    groups={'merge':dict(parts=['branch'],mainline_intervals_m={'main':[500,520]})}
    p=Protection({'main':1200,'branch':400},groups,length=180,margin=25,path_local_margin={'branch_train','main_train'})
    e=Engine(p,0,rolling_parts={'main','branch'})
    e.rolling=ExpandedRolling(e,{'main','branch'},{'branch_train','main_train'})
    # branch_train merges onto main at 500 and stops at 550 (so parked end extends back to ~447 on main),
    # then continues to 1100. main_train rolls past 447->850 on main. Neither may collide on park().
    def branch_train():
        yield Task('service:b:0',[[dict(segments=[segment('branch',100,400,10),segment('main',500,550,10)])]],0)
        yield Task('service:b:1',[[dict(segments=[segment('main',550,1100,10)])]],e.now+10)
    def main_train():
        yield Task('service:m:0',[[dict(segments=[segment('main',200,850,10)])]],0)
    e.add('branch_train',branch_train(),'branch',100)
    e.add('main_train',main_train(),'main',200)
    e.run(300)
    assert e.completed=={'branch_train','main_train'}
    assert not e.audit()['occupancy_errors']
    assert not e.check_body_coverage()['unprotected_body_samples']
