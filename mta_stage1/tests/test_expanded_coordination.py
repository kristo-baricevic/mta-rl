import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from physical_core import Engine,Protection,Route,Task
from expanded_rolling import ExpandedRolling


def seg(p,a,b):return dict(part_id=p,from_m=a,to_m=b,length_m=abs(b-a),speed_cap_m_s=10)


def test_dyckman_clearance_uses_due_time_final_crossing_and_rear_protection():
    from expanded_coordination import ExpandedCoordinator
    from physical_core import Route
    p = Protection({'main': 3000}, {}, length=100)
    e = Engine(p, 0, rolling_parts={'main'})
    c = ExpandedCoordinator(e, {'arrival', 'yard', 'other'})
    approach = Route([seg('main', 100, 500)], p, 'arrival')
    away = Route([seg('main', 1900, 2400)], p, 'arrival')
    phases = [dict(segments=[seg('main', 1000, 530)]), dict(segments=[seg('main', 530, 1500)])]
    c.begin('yard', phases)
    c.inwood_exits['yard'] = 20
    assert c.inwood_blocker(approach, 20) is None
    e.now = 20
    assert c.inwood_blocker(away, 20) is None
    assert c.inwood_blocker(approach, 19) is None
    assert c.inwood_blocker(approach, 20) == 'yard'
    c.phase('yard', 1)
    last = c.maneuvers['yard']['routes'][1]
    shared = last.resources & approach.resources
    boundary = max(last.spans[r][1] for r in shared)
    e.rolling.states['yard'] = {'x': boundary}
    assert c.inwood_blocker(approach, 20) == 'yard'
    e.rolling.states['yard']['x'] = boundary + 1
    p.acquire('yard', shared)
    assert c.inwood_blocker(approach, 20) == 'yard'
    p.release_except('yard', set())
    assert c.inwood_blocker(approach, 20) is None
    c.begin('other', phases)
    c.inwood_exits['other'] = 20
    assert c.inwood_blocker(approach, 20) == 'other'


def test_follower_cannot_block_the_exit_of_its_own_assigned_storage_spot():
    from expanded_coordination import ExpandedCoordinator
    p = Protection({k: 2000 for k in ('approach', 'terminal', 'yard')}, {}, length=100)
    e = Engine(p, 0, rolling_parts=set(p.lengths))
    c = ExpandedCoordinator(e, {'follower', 'parked'})
    phases = [dict(segments=[seg('approach', 100, 600)]),
              dict(segments=[seg('approach', 600, 2000), seg('terminal', 0, 700)]),
              dict(segments=[seg('terminal', 700, 2000), seg('yard', 0, 600)])]
    c.begin('follower', phases)
    leg, final, storage = c.maneuvers['follower']['routes']
    task = Task('service:inbound:10', [[phases[0]]], 0)
    c.dyckman_approaches['follower'] = task.label
    p.park('parked', *storage.end)
    assert c.local_maneuver('follower', task, leg)[0] == [leg, final, storage]
    assert not c.permits('follower', task, [leg])
    c.dyckman_waited.add('follower')
    assert not c.permits('follower', task, [leg])
    p.remove('parked')
    assert c.permits('follower', task, [leg])
    assert c.claims['follower'][1] == [leg]
    c.phase('follower', 1)
    assert 'follower' not in c.claims
    onward = Task('service:inbound:11', [[phases[1]]], 0)
    assert c.local_maneuver('follower', onward, final)[0] == [final, storage]


def test_opposing_trains_do_not_enter_the_same_single_track_together():
    from expanded_coordination import ExpandedCoordinator
    p=Protection({p:1000 for p in ('west','shared','east','out_w','out_e')},{},length=100)
    e=Engine(p,0,rolling_parts=set(p.lengths));e.rolling=ExpandedRolling(e,set(p.lengths),{'a','b'})
    e.coordinator=ExpandedCoordinator(e,{'a','b'})
    def run(path):yield Task('service:trip:0',[[dict(segments=path)]],0)
    e.add('a',run([seg('west',100,1000),seg('shared',0,1000),seg('out_e',0,900)]),'west',100)
    e.add('b',run([seg('east',900,0),seg('shared',1000,0),seg('out_w',1000,100)]),'east',900)
    e.run(700)
    assert e.completed=={'a','b'}
    assert not e.audit()['occupancy_errors']
    assert not e.check_body_coverage()['unprotected_body_samples']


def test_following_trains_can_share_a_direction_without_whole_route_locking():
    from expanded_coordination import ExpandedCoordinator
    p=Protection({'track':5000},{},length=100)
    e=Engine(p,0,rolling_parts={'track'});e.rolling=ExpandedRolling(e,{'track'},{'a','b'})
    e.coordinator=ExpandedCoordinator(e,{'a','b'})
    def run(start,end):yield Task('service:trip:0',[[dict(segments=[seg('track',start,end)])]],0)
    e.add('a',run(500,4500),'track',500);e.add('b',run(100,4000),'track',100)
    e.run(30)
    assert e.positions['a'][1]>500 and e.positions['b'][1]>100


def test_storage_entry_waits_outside_the_exit_path_until_the_slot_is_vacant():
    from expanded_coordination import ExpandedCoordinator
    p=Protection({p:1000 for p in ('arrival','yard','out')},{},length=100)
    e=Engine(p,0,rolling_parts=set(p.lengths));e.rolling=ExpandedRolling(e,set(p.lengths),{'a','b'})
    e.coordinator=ExpandedCoordinator(e,{'a','b'})
    def arrival():yield Task('expanded_empty:entry',[[dict(segments=[seg('arrival',100,1000),seg('yard',0,900)])]],0)
    def departure():yield Task('expanded_empty:exit',[[dict(segments=[seg('yard',900,0),seg('out',0,900)])]],60)
    e.add('a',arrival(),'arrival',100);e.add('b',departure(),'yard',900)
    e.run(30);assert e.positions['a']==('arrival',100)
    e.run(500);assert e.completed=={'a','b'}


def test_long_empty_trip_does_not_claim_a_distant_platform_before_its_approach():
    from expanded_coordination import ExpandedCoordinator
    p=Protection({'track':5000,'exit':1000},{},length=100)
    e=Engine(p,0,rolling_parts=set(p.lengths));e.rolling=ExpandedRolling(e,set(p.lengths),{'empty','service'})
    e.coordinator=ExpandedCoordinator(e,{'empty','service'},platforms={'track':[100,3000,4500]})
    def empty():yield Task('expanded_empty:long',[[dict(segments=[seg('track',100,4500)])]],0)
    def service():
        yield Task('service:trip:0',[[dict(segments=[seg('track',4000,4500)])]],0)
        yield Task('service:trip:1',[[dict(segments=[seg('track',4500,5000),seg('exit',0,900)])]],e.now+10)
    e.add('empty',empty(),'track',100);e.add('service',service(),'track',4000)
    e.run(250)
    assert 'service' in e.completed
    assert e.positions['empty'][1]>100
    assert not e.audit()['occupancy_errors']


def test_terminal_entry_checks_the_berth_needed_after_reversing():
    from expanded_coordination import ExpandedCoordinator
    p=Protection({'approach':1000,'terminal':1000,'out':1000},{},length=100)
    e=Engine(p,0,rolling_parts=set(p.lengths));e.rolling=ExpandedRolling(e,set(p.lengths),{'arrival','departure'})
    e.coordinator=ExpandedCoordinator(e,{'arrival','departure'})
    phases=[dict(segments=[seg('approach',100,1000),seg('terminal',500,300)]),
            dict(segments=[seg('terminal',300,900)],pause_before_s=120)]
    def arrival():
        e.coordinator.begin('arrival',phases)
        for index,phase in enumerate(phases):
            e.coordinator.phase('arrival',index)
            yield Task('expanded_empty:arrival',[[dict(phase,pause_before_s=0)]],e.now+phase.get('pause_before_s',0))
        e.coordinator.end('arrival')
    def departure():
        yield Task('service:departure:0',[[dict(segments=[seg('terminal',900,0),seg('out',0,900)])]],60)
    e.add('arrival',arrival(),'approach',100);e.add('departure',departure(),'terminal',900)
    e.run(1000)
    assert e.completed=={'arrival','departure'}
    assert not e.audit()['occupancy_errors']


def test_yard_exit_does_not_claim_the_platform_a_train_ahead_needs():
    from expanded_coordination import ExpandedCoordinator
    p=Protection({'yard':2000,'platform':1000,'out':1000},{},length=100)
    e=Engine(p,0,rolling_parts=set(p.lengths));e.rolling=ExpandedRolling(e,set(p.lengths),{'rear','front'})
    e.coordinator=ExpandedCoordinator(e,{'rear','front'})
    def train(v,start,ready):
        yield Task('expanded_empty:'+v,[[dict(segments=[seg('yard',start,2000),seg('platform',0,900)])]],ready)
        yield Task('service:'+v+':0',[[dict(segments=[seg('platform',900,1000),seg('out',0,900 if v=='front' else 500)])]],e.now+10)
    e.add('rear',train('rear',100,0),'yard',100)
    e.add('front',train('front',500,60),'yard',500)
    e.run(1000)
    assert e.completed=={'front','rear'}
    assert not e.audit()['occupancy_errors']


def test_reversal_keeps_its_promise_during_preparation():
    from expanded_coordination import ExpandedCoordinator
    p=Protection({'approach':1000,'terminal':1000,'other':1000},{},length=100)
    e=Engine(p,0,rolling_parts=set(p.lengths));e.rolling=ExpandedRolling(e,set(p.lengths),{'turning','other'})
    e.coordinator=ExpandedCoordinator(e,{'turning','other'})
    phases=[dict(segments=[seg('approach',100,1000),seg('terminal',500,300)]),
            dict(segments=[seg('terminal',300,900)],pause_before_s=120)]
    def turning():
        e.coordinator.begin('turning',phases)
        for index,phase in enumerate(phases):
            e.coordinator.phase('turning',index)
            yield Task('expanded_empty:turning',[[dict(phase,pause_before_s=0)]],e.now+phase.get('pause_before_s',0))
        e.coordinator.end('turning')
    def other():
        yield Task('service:other:0',[[dict(segments=[seg('other',100,1000),seg('terminal',1000,900)])]],150)
    e.add('turning',turning(),'approach',100);e.add('other',other(),'other',100)
    e.run(200)
    assert e.positions['turning']==('terminal',300)
    assert e.positions['other']==('other',100)
    e.run(500)
    assert 'turning' in e.completed
    assert not e.audit()['occupancy_errors']


def test_arrival_uses_clear_approach_but_waits_before_terminal_crossover():
    from expanded_coordination import ExpandedCoordinator
    p=Protection({'approach':3000,'terminal':1000,'out':1000},{},length=100)
    e=Engine(p,0,rolling_parts=set(p.lengths));e.rolling=ExpandedRolling(e,set(p.lengths),{'arrival','departure'})
    e.coordinator=ExpandedCoordinator(e,{'arrival','departure'})
    e.coordinator.directions={'approach':{1},'terminal':{-1,1}}
    def arrival():
        yield Task('service:arrival:0',[[dict(segments=[seg('approach',100,3000),seg('terminal',0,900)])]],0)
    def departure():
        yield Task('service:departure:0',[[dict(segments=[seg('terminal',900,0),seg('out',0,900)])]],400)
    e.add('arrival',arrival(),'approach',100);e.add('departure',departure(),'terminal',900)
    e.run(350)
    assert e.positions['arrival'][0]=='approach'
    assert 2500<e.positions['arrival'][1]<2950
    e.run(1000)
    assert e.completed=={'arrival','departure'}
    assert not e.audit()['occupancy_errors']
    assert not e.check_body_coverage()['unprotected_body_samples']


def test_approach_waits_before_an_earlier_crossover_used_by_departures():
    from expanded_coordination import ExpandedCoordinator
    groups={'exit':dict(parts=[],mainline_intervals_m={'approach':[1500,1600]}),
            'entry':dict(parts=[],mainline_intervals_m={'approach':[2000,2100]})}
    p=Protection({'approach':3000,'terminal':1000,'out':1000},groups,length=100)
    e=Engine(p,0,rolling_parts=set(p.lengths));e.rolling=ExpandedRolling(e,set(p.lengths),{'arrival','departure'})
    e.coordinator=ExpandedCoordinator(e,{'arrival','departure'},directions={'approach':{1}})
    def arrival():
        yield Task('service:arrival:0',[[dict(segments=[seg('approach',100,3000),seg('terminal',0,900)])]],0)
    def departure():
        yield Task('service:departure:0',[[dict(segments=[seg('terminal',900,0),seg('approach',2050,1550),seg('out',0,900)])]],400)
    e.add('arrival',arrival(),'approach',100);e.add('departure',departure(),'terminal',900)
    e.run(350)
    assert e.positions['arrival'][0]=='approach'
    assert 1000<e.positions['arrival'][1]<1450
    e.run(1500)
    assert e.completed=={'arrival','departure'}
    assert not e.audit()['occupancy_errors']


def test_long_empty_journey_reserves_its_local_exit_against_opposing_entry():
    from expanded_coordination import ExpandedCoordinator
    p=Protection({p:2000 for p in ['west','shared','far','east','out']},{},length=100)
    e=Engine(p,0,rolling_parts=set(p.lengths));e.rolling=ExpandedRolling(e,set(p.lengths),{'long','opposing'})
    e.coordinator=ExpandedCoordinator(e,{'long','opposing'},platforms={'far':[1500]})
    def long():yield Task('expanded_empty:long',[[dict(segments=[seg('west',100,2000),seg('shared',0,2000),seg('far',0,1900)])]],0)
    def opposing():yield Task('expanded_empty:opposing',[[dict(segments=[seg('east',100,2000),seg('shared',2000,0),seg('out',0,1900)])]],30)
    e.add('long',long(),'west',100);e.add('opposing',opposing(),'east',100)
    e.run(1800)
    assert e.completed=={'long','opposing'}
    assert not e.audit()['occupancy_errors']
    records={r['vehicle_id']:r for r in e.moves}
    assert records['opposing']['motion_start_s']<500
    assert records['opposing']['motion_start_s']<records['long']['end_s']


def test_exit_clearance_platform_cannot_be_taken_by_an_incoming_turnback():
    from expanded_coordination import ExpandedCoordinator
    p=Protection({p:2000 for p in ['west','shared','far','branch','out']},{},length=100)
    e=Engine(p,0,rolling_parts=set(p.lengths));e.rolling=ExpandedRolling(e,set(p.lengths),{'long','turnback'})
    e.coordinator=ExpandedCoordinator(e,{'long','turnback'},platforms={'far':[1500]})
    def long():yield Task('expanded_empty:long',[[dict(segments=[seg('west',100,2000),seg('shared',0,2000),seg('far',0,1900)])]],0)
    def turnback():
        yield Task('service:arrival:0',[[dict(segments=[seg('branch',100,2000),seg('far',1600,1500)])]],20)
        yield Task('service:departure:0',[[dict(segments=[seg('far',1500,0),seg('out',0,1900)])]],max(700,e.now))
    e.add('long',long(),'west',100);e.add('turnback',turnback(),'branch',100)
    e.run(200)
    assert e.positions['turnback']==('branch',100)
    e.run(1800)
    assert e.completed=={'long','turnback'}
    assert not e.audit()['occupancy_errors']


def test_moving_train_ahead_can_clear_a_followers_destination_promise():
    from expanded_coordination import ExpandedCoordinator
    p=Protection({'track':5000,'out':1000},{},length=100)
    e=Engine(p,0,rolling_parts=set(p.lengths));e.rolling=ExpandedRolling(e,set(p.lengths),{'rear','front'})
    e.coordinator=ExpandedCoordinator(e,{'rear','front'},platforms={'track':[2000,4000]})
    def rear():yield Task('expanded_empty:rear',[[dict(segments=[seg('track',100,4000)])]],0)
    def front():
        yield Task('service:front:0',[[dict(segments=[seg('track',700,1000)])]],0)
        yield Task('service:front:1',[[dict(segments=[seg('track',1000,2000)])]],e.now+10)
        yield Task('service:front:2',[[dict(segments=[seg('track',2000,5000),seg('out',0,900)])]],e.now+10)
    e.add('front',front(),'track',700);e.add('rear',rear(),'track',100)
    e.run(1200)
    assert e.completed=={'rear','front'}
    assert not e.audit()['occupancy_errors']


def test_express_promise_does_not_trap_local_train_ahead():
    from expanded_coordination import ExpandedCoordinator
    p=Protection({'track':5000,'out':1000},{},length=100)
    e=Engine(p,0,rolling_parts=set(p.lengths));e.rolling=ExpandedRolling(e,set(p.lengths),{'rear','front'})
    e.coordinator=ExpandedCoordinator(e,{'rear','front'})
    def rear():yield Task('service:express:0',[[dict(segments=[seg('track',100,4000)])]],0)
    def front():
        yield Task('service:local:0',[[dict(segments=[seg('track',700,2000)])]],0)
        yield Task('service:local:1',[[dict(segments=[seg('track',2000,4000)])]],e.now+10)
        yield Task('service:local:2',[[dict(segments=[seg('track',4000,5000),seg('out',0,900)])]],e.now+10)
    e.add('front',front(),'track',700);e.add('rear',rear(),'track',100)
    e.run(1200)
    assert e.completed=={'rear','front'}
    assert not e.audit()['occupancy_errors']


def test_empty_reversal_checks_first_clear_platform_of_next_long_leg():
    from expanded_coordination import ExpandedCoordinator
    p=Protection({p:5000 for p in ['entry','track','out']},{},length=100)
    e=Engine(p,0,rolling_parts=set(p.lengths));e.rolling=ExpandedRolling(e,set(p.lengths),{'empty','service'})
    e.coordinator=ExpandedCoordinator(e,{'empty','service'},platforms={'track':[1500,3000,4000]})
    phases=[dict(segments=[seg('entry',100,5000),seg('track',1700,1500)]),dict(segments=[seg('track',1500,4500)],pause_before_s=120)]
    def empty():
        e.coordinator.begin('empty',phases)
        for i,phase in enumerate(phases):
            e.coordinator.phase('empty',i)
            yield Task('expanded_empty:reverse',[[dict(phase,pause_before_s=0)]],e.now+phase.get('pause_before_s',0))
        e.coordinator.end('empty')
    def service():yield Task('service:opposing:0',[[dict(segments=[seg('track',3000,0),seg('out',0,4900)])]],600)
    e.add('empty',empty(),'entry',100);e.add('service',service(),'track',3000)
    e.run(2500)
    assert e.completed=={'empty','service'}
    assert not e.audit()['occupancy_errors']


def test_empty_exit_waits_for_an_already_moving_opposing_service():
    from expanded_coordination import ExpandedCoordinator
    p=Protection({p:2000 for p in ['track','yard','out','far']},{},length=100)
    e=Engine(p,0,rolling_parts=set(p.lengths));e.rolling=ExpandedRolling(e,set(p.lengths),{'empty','service'})
    e.coordinator=ExpandedCoordinator(e,{'empty','service'},platforms={'far':[1500]},directions={'track':{1}})
    def service():yield Task('service:incoming:0',[[dict(segments=[seg('track',100,2000),seg('out',0,1900)])]],0)
    def empty():yield Task('expanded_empty:exit',[[dict(segments=[seg('yard',100,2000),seg('track',1800,500),seg('far',0,1900)])]],20)
    e.add('service',service(),'track',100);e.add('empty',empty(),'yard',100)
    e.run(1500)
    assert e.completed=={'empty','service'}
    assert not e.audit()['occupancy_errors']


def test_reversal_envelope_protects_nearby_platform_not_only_centre_path():
    from expanded_coordination import ExpandedCoordinator
    p=Protection({p:2000 for p in ['track','yard','out']},{},length=100)
    e=Engine(p,0,rolling_parts=set(p.lengths));e.rolling=ExpandedRolling(e,set(p.lengths),{'empty','service'})
    e.coordinator=ExpandedCoordinator(e,{'empty','service'})
    phases=[dict(segments=[seg('yard',100,2000),seg('track',1100,1010)]),dict(segments=[seg('track',1010,1500),seg('out',0,1900)],pause_before_s=120)]
    def empty():
        e.coordinator.begin('empty',phases)
        for i,phase in enumerate(phases):
            e.coordinator.phase('empty',i)
            yield Task('expanded_empty:reverse',[[dict(phase,pause_before_s=0)]],e.now+phase.get('pause_before_s',0))
        e.coordinator.end('empty')
    def service():
        yield Task('service:incoming:0',[[dict(segments=[seg('track',100,1000)])]],20)
        yield Task('service:incoming:1',[[dict(segments=[seg('track',1000,1900)])]],e.now+10)
    e.add('empty',empty(),'yard',100);e.add('service',service(),'track',100)
    e.run(1500)
    assert e.completed=={'empty','service'}
    assert not e.audit()['occupancy_errors']


def test_reversal_clearance_promise_releases_after_train_passes_first_platform():
    from expanded_coordination import ExpandedCoordinator
    p=Protection({'entry':1000,'track':20000},{},length=100)
    e=Engine(p,0,rolling_parts=set(p.lengths));e.rolling=ExpandedRolling(e,set(p.lengths),{'empty'})
    e.coordinator=ExpandedCoordinator(e,{'empty'},platforms={'track':[1500,10000]})
    phases=[dict(segments=[seg('entry',100,1000),seg('track',700,500)]),dict(segments=[seg('track',500,19000)],pause_before_s=120)]
    def train():
        e.coordinator.begin('empty',phases)
        for i,phase in enumerate(phases):
            e.coordinator.phase('empty',i)
            yield Task('expanded_empty:reverse',[[dict(phase,pause_before_s=0)]],e.now+phase.get('pause_before_s',0))
        e.coordinator.end('empty')
    e.add('empty',train(),'entry',100);e.run(600);e.coordinator.cleanup()
    assert e.positions['empty'][1]>1500+100
    assert not e.completed
    assert 'empty' not in e.coordinator.claims


def test_followers_future_reversal_cannot_trap_train_already_ahead():
    from expanded_coordination import ExpandedCoordinator
    p=Protection({'track':5000,'out':1000},{},length=100)
    e=Engine(p,0,rolling_parts=set(p.lengths));e.rolling=ExpandedRolling(e,set(p.lengths),{'rear','front'})
    e.coordinator=ExpandedCoordinator(e,{'rear','front'})
    phases=[dict(segments=[seg('track',100,4000)]),dict(segments=[seg('track',4000,2000)],pause_before_s=120)]
    def rear():
        e.coordinator.begin('rear',phases)
        for i,phase in enumerate(phases):
            e.coordinator.phase('rear',i)
            yield Task('expanded_empty:reverse',[[dict(phase,pause_before_s=0)]],e.now+phase.get('pause_before_s',0))
        e.coordinator.end('rear')
    def front():
        yield Task('service:front:0',[[dict(segments=[seg('track',700,1000)])]],0)
        yield Task('service:front:1',[[dict(segments=[seg('track',1000,4000)])]],e.now+10)
        yield Task('service:front:2',[[dict(segments=[seg('track',4000,5000),seg('out',0,900)])]],e.now+10)
    e.add('front',front(),'track',700);e.add('rear',rear(),'track',100)
    e.run(1500)
    assert e.completed=={'front','rear'}
    assert not e.audit()['occupancy_errors']


def test_first_platform_clearance_does_not_authorize_the_rest_of_long_leg():
    from expanded_coordination import ExpandedCoordinator
    p=Protection({'entry':1000,'track':20000,'out':1000},{},length=100)
    e=Engine(p,0,rolling_parts=set(p.lengths));e.rolling=ExpandedRolling(e,set(p.lengths),{'empty','front'})
    e.coordinator=ExpandedCoordinator(e,{'empty','front'},platforms={'track':[1500]})
    phases=[dict(segments=[seg('entry',100,1000),seg('track',700,500)]),dict(segments=[seg('track',500,19000)],pause_before_s=120)]
    def empty():
        e.coordinator.begin('empty',phases)
        for i,phase in enumerate(phases):
            e.coordinator.phase('empty',i)
            yield Task('expanded_empty:reverse',[[dict(phase,pause_before_s=0)]],e.now+phase.get('pause_before_s',0))
        e.coordinator.end('empty')
    def front():yield Task('service:front:0',[[dict(segments=[seg('track',19000,20000),seg('out',0,900)])]],1000)
    e.add('empty',empty(),'entry',100);e.add('front',front(),'track',19000)
    e.run(600)
    assert e.positions['empty'][1]<=1500+1e-5
    e.run(4000)
    assert e.completed=={'empty','front'}
    assert not e.audit()['occupancy_errors']


def test_turnback_checks_intermediate_berth_before_promising_departure_side():
    from expanded_coordination import ExpandedCoordinator
    from physical_core import Route
    p=Protection({'arrival':1000,'departure':1000},{},length=100)
    e=Engine(p,0,rolling_parts=set(p.lengths));e.rolling=ExpandedRolling(e,set(p.lengths),{'turning','ahead'})
    e.coordinator=ExpandedCoordinator(e,{'turning','ahead'})
    phases=[dict(segments=[seg('arrival',100,900)]),dict(segments=[seg('arrival',900,500),seg('departure',0,900)],pause_before_s=120)]
    p.park('ahead','arrival',900)
    e.coordinator.begin('turning',phases)
    task=Task('expanded_empty:turn',[[phases[0]]],0)
    assert not e.coordinator.grant('turning',task,Route(phases[0]['segments'],p,'turning'))
    assert 'turning' not in e.coordinator.claims


import pytest


def test_merge_keeps_waiting_trains_place_when_dispatch_checks_newcomer_first():
    from expanded_coordination import ExpandedCoordinator
    from physical_core import Route
    p=Protection({'old':1000,'new':1000,'shared':1000},{},length=100)
    e=Engine(p,0,rolling_parts=set(p.lengths))
    e.rolling=ExpandedRolling(e,set(p.lengths),{'old','new'})
    e.coordinator=ExpandedCoordinator(e,{'old','new'})
    def train(v):
        yield Task('service:'+v+':0',[[dict(segments=[seg(v,100,1000),seg('shared',0,500)])]],0)
    e.add('old',train('old'),'old',100);e.add('new',train('new'),'new',100)
    old=e.pending['old'][0];new=e.pending['new'][0]
    old_route=e.pending_routes['old'][0][0];new_route=e.pending_routes['new'][0][0]
    p.park('occupant','shared',500)
    assert not e.coordinator.grant('old',old,old_route)
    e.now=10
    assert not e.coordinator.grant('new',new,new_route)
    p.remove('occupant');e.now=20
    assert not e.coordinator.grant('new',new,new_route)
    assert e.coordinator.grant('old',old,old_route)


def test_merge_waiter_does_not_prevent_train_in_front_from_clearing():
    from expanded_coordination import ExpandedCoordinator
    p=Protection({'track':2000,'branch':1000,'exit':1000},{},length=100)
    e=Engine(p,0,rolling_parts=set(p.lengths))
    e.rolling=ExpandedRolling(e,set(p.lengths),{'waiting','front'})
    e.coordinator=ExpandedCoordinator(e,{'waiting','front'})
    def waiting():
        yield Task('service:waiting:0',[[dict(segments=[seg('branch',100,1000),seg('track',0,1500)])]],0)
        yield Task('service:waiting:1',[[dict(segments=[seg('track',1500,2000),seg('exit',0,400)])]],e.now+10)
    def front():
        yield Task('service:front:0',[[dict(segments=[seg('track',1500,1700)])]],30)
        yield Task('service:front:1',[[dict(segments=[seg('track',1700,2000),seg('exit',0,900)])]],e.now+10)
    e.add('waiting',waiting(),'branch',100);e.add('front',front(),'track',1500)
    e.run(1000)
    assert e.completed=={'waiting','front'}
    assert not e.audit()['occupancy_errors']


def test_merge_dependency_expires_as_soon_as_intermediate_train_clears():
    from expanded_coordination import ExpandedCoordinator
    from physical_core import Route
    p = Protection({'shared': 2000}, {}, length=100)
    e = Engine(p, 0, rolling_parts={'shared'})
    coordinator = ExpandedCoordinator(e, {'old', 'middle', 'next'})
    def waiting(vehicle, start, end, order):
        route = Route([seg('shared', start, end)], p, vehicle)
        coordinator.admission_queue[vehicle] = (None, [route], order)
    waiting('old', 100, 700, 1)
    waiting('middle', 700, 1400, 2)
    p.park('middle', 'shared', 700)
    p.park('next', 'shared', 1400)
    assert coordinator.needs_train_to_clear('old', 'next')
    p.park('middle', 'shared', 1000)
    assert not coordinator.needs_train_to_clear('old', 'next')


def test_waiting_approach_goes_before_a_stream_of_later_arrivals():
    from expanded_coordination import ExpandedCoordinator
    names=['z_old','a_new','b_new','c_new']
    lengths={p:1000 for p in [*names,'shared','occupant_exit',*(v+'_exit' for v in names)]}
    p=Protection(lengths,{},length=100)
    e=Engine(p,0,rolling_parts=set(lengths))
    e.rolling=ExpandedRolling(e,set(lengths),set(names)|{'occupant'})
    e.coordinator=ExpandedCoordinator(e,set(names)|{'occupant'},directions={v:{1} for v in names})
    def train(v,ready):
        yield Task('service:'+v+':0',[[dict(segments=[seg(v,900,1000),seg('shared',0,500)])]],ready)
        yield Task('service:'+v+':1',[[dict(segments=[seg('shared',500,1000),seg(v+'_exit',0,900)])]],e.now+10)
    def occupant():
        yield Task('service:occupant:0',[[dict(segments=[seg('shared',500,1000),seg('occupant_exit',0,900)])]],60)
    e.add('occupant',occupant(),'shared',500)
    for i,v in enumerate(names):e.add(v,train(v,i*15),v,900)
    e.run(1200)
    assert e.completed==set(names)|{'occupant'}
    arrivals=sorted((r['end_s'],r['vehicle_id']) for r in e.moves if r['vehicle_id'] in names and r['label'].endswith(':0'))
    assert [v for _,v in arrivals]==names
    assert not e.audit()['occupancy_errors']
    assert not e.check_body_coverage()['unprotected_body_samples']

@pytest.mark.parametrize('other_label',['service:incoming','expanded_empty:incoming'])
@pytest.mark.parametrize('platforms',[{'lead':[500],'far':[1500]},{'lead':[500],'shared':[1000]}])
@pytest.mark.parametrize('service_ready',[300,450])
def test_middle_of_long_empty_route_cannot_admit_opposing_traffic(service_ready,platforms,other_label):
    from expanded_coordination import ExpandedCoordinator
    p=Protection({p:2000 for p in ['yard','lead','shared','far','out']},{},length=100)
    e=Engine(p,0,rolling_parts=set(p.lengths));e.rolling=ExpandedRolling(e,set(p.lengths),{'empty','service'})
    e.coordinator=ExpandedCoordinator(e,{'empty','service'},platforms=platforms,directions={'shared':{1}})
    def empty():yield Task('expanded_empty:long',[[dict(segments=[seg('yard',100,2000),seg('lead',0,2000),seg('shared',1800,200),seg('far',0,1900)])]],0)
    def service():
        yield Task(other_label+':0',[[dict(segments=[seg('shared',100,1700)])]],service_ready)
        yield Task(other_label+':1',[[dict(segments=[seg('shared',1700,2000),seg('out',0,1900)])]],e.now+10)
    e.add('empty',empty(),'yard',100);e.add('service',service(),'shared',100)
    e.run(460)
    from expanded_diagnostics import vehicle_state
    waiting,owner=('empty','service') if service_ready==300 else ('service','empty')
    assert any(b['owner']==owner for b in vehicle_state(e,waiting)['blockers'])
    e.run(2000)
    assert e.completed=={'empty','service'}
    assert not e.audit()['occupancy_errors']
    assert not e.check_body_coverage()['unprotected_body_samples']


def test_oneway_mainline_followers_share_a_leg_via_rolling_protection():
    from expanded_coordination import ExpandedCoordinator
    p=Protection({'main':4000,'out':1000},{},length=100)
    e=Engine(p,0,rolling_parts={'main','out'})
    e.rolling=ExpandedRolling(e,{'main','out'},{'lead','follow'})
    e.coordinator=ExpandedCoordinator(e,{'lead','follow'},directions={'main':{1},'out':{1}})
    def lead():
        yield Task('service:lead:0',[[dict(segments=[seg('main',500,3500)])]],0)
        yield Task('service:lead:1',[[dict(segments=[seg('main',3500,4000),seg('out',0,900)])]],e.now+10)
    def follow():
        yield Task('service:follow:0',[[dict(segments=[seg('main',100,3500)])]],0)
        yield Task('service:follow:1',[[dict(segments=[seg('main',3500,4000),seg('out',0,500)])]],e.now+10)
    e.add('lead',lead(),'main',500);e.add('follow',follow(),'main',100)
    e.run(40)
    # Follower must start moving while leader is still traveling to the same next station.
    assert e.positions['lead'][1]<3500 and e.positions['follow'][1]>150
    e.run(1000)
    assert e.completed=={'lead','follow'}
    assert not e.audit()['occupancy_errors']
    assert not e.check_body_coverage()['unprotected_body_samples']


def test_empty_move_still_waits_for_opposing_moving_oneway_service():
    from expanded_coordination import ExpandedCoordinator
    p=Protection({'main':3000,'yard':1000,'out':1000},{},length=100)
    e=Engine(p,0,rolling_parts=set(p.lengths))
    e.rolling=ExpandedRolling(e,set(p.lengths),{'svc','empty'})
    e.coordinator=ExpandedCoordinator(e,{'svc','empty'},directions={'main':{1},'out':{1}})
    def svc():
        yield Task('service:svc:0',[[dict(segments=[seg('main',100,2900)])]],0)
        yield Task('service:svc:1',[[dict(segments=[seg('main',2900,3000),seg('out',0,900)])]],e.now+10)
    def empty():
        yield Task('expanded_empty:back',[[dict(segments=[seg('yard',100,1000),seg('main',2500,200)])]],30)
    e.add('svc',svc(),'main',100);e.add('empty',empty(),'yard',100)
    e.run(100)
    assert e.positions['empty']==('yard',100)
    e.run(1200)
    assert e.completed=={'svc','empty'}
    assert not e.audit()['occupancy_errors']
    assert not e.check_body_coverage()['unprotected_body_samples']


def test_upstream_blocked_turnaround_does_not_freeze_unrelated_opposite_platform():
    from expanded_coordination import ExpandedCoordinator
    from physical_core import Route
    p=Protection({'south':2000,'loop':1000,'north':2000},{},length=100)
    e=Engine(p,0,rolling_parts=set(p.lengths))
    e.coordinator=ExpandedCoordinator(e,{'south_turn','north_thru','blocker'})
    p.park('blocker','south',1500)
    phases=[
        dict(segments=[seg('south',100,1500)]),
        dict(segments=[seg('south',1500,2000),seg('loop',0,1000),seg('north',0,500)]),
    ]
    e.coordinator.begin('south_turn',phases)
    t_south=Task('service:south:0',[[phases[0]]],0)
    r_south=Route(phases[0]['segments'],p,'south_turn')
    e.pending['south_turn']=(t_south,0)
    e.pending_routes['south_turn']=[[r_south]]
    assert not e.coordinator.grant('south_turn',t_south,r_south)
    # Southbound train is blocked at its own intermediate stop ('blocker' at south@1500);
    # it must not freeze a northbound train from using empty north@500.
    t_north=Task('service:north:0',[[dict(segments=[seg('north',1500,500)])]],10)
    r_north=Route([seg('north',1500,500)],p,'north_thru')
    e.pending['north_thru']=(t_north,10)
    e.pending_routes['north_thru']=[[r_north]]
    assert e.coordinator.grant('north_thru',t_north,r_north)


def test_oneway_follower_waits_for_pending_backward_reversal_ahead():
    from expanded_coordination import ExpandedCoordinator
    p=Protection({'main':3000,'yard':1000},{},length=100)
    e=Engine(p,0,rolling_parts=set(p.lengths))
    e.rolling=ExpandedRolling(e,set(p.lengths),{'leader','follower'})
    e.coordinator=ExpandedCoordinator(e,{'leader','follower'},directions={'main':{1}})
    # Leader is parked at main@1500 with a future maneuver going to main@2500
    # then reversing back through main@1500..1000 into yard.
    rev_phases=[
        dict(segments=[seg('main',1500,2500)]),
        dict(segments=[seg('main',2500,1000),seg('yard',0,900)],pause_before_s=60),
    ]
    def leader():
        e.coordinator.begin('leader',rev_phases)
        for i,ph in enumerate(rev_phases):
            e.coordinator.phase('leader',i)
            yield Task('service:lead:0' if i==0 else 'expanded_empty:rev',[[dict(ph,pause_before_s=0)]],
                       200 if i==0 else e.now+ph.get('pause_before_s',0))
        e.coordinator.end('leader')
    def follower():
        yield Task('service:fol:0',[[dict(segments=[seg('main',100,1500)])]],0)
    e.add('leader',leader(),'main',1500);e.add('follower',follower(),'main',100)
    e.run(100)
    # Follower must stay at main@100 clear of leader's reversal path until leader clears.
    assert e.positions['follower']==('main',100)
    e.run(1200)
    assert e.completed=={'leader','follower'}
    assert not e.audit()['occupancy_errors']
    assert not e.check_body_coverage()['unprotected_body_samples']


def test_converging_maneuver_waits_for_moving_oneway_train_targeting_same_berth():
    from expanded_coordination import ExpandedCoordinator
    p=Protection({'main':3000,'loop':1000,'out':1000},{},length=100)
    e=Engine(p,0,rolling_parts=set(p.lengths))
    e.rolling=ExpandedRolling(e,set(p.lengths),{'thru','turn'})
    e.coordinator=ExpandedCoordinator(e,{'thru','turn'},directions={'main':{1},'out':{1}})
    def thru():
        yield Task('service:thru:0',[[dict(segments=[seg('main',100,2000)])]],0)
        yield Task('service:thru:1',[[dict(segments=[seg('main',2000,3000),seg('out',0,900)])]],e.now+10)
    def turn():
        yield Task('expanded_empty:loop',[[dict(segments=[seg('loop',100,1000),seg('main',1800,2000)])]],20)
    e.add('thru',thru(),'main',100);e.add('turn',turn(),'loop',100)
    e.run(100)
    # While 'thru' is actively moving toward main@2000, 'turn' must wait instead of colliding at park().
    assert e.positions['turn']==('loop',100)
    e.run(1000)
    assert e.completed=={'thru','turn'}
    assert not e.audit()['occupancy_errors']
    assert not e.check_body_coverage()['unprotected_body_samples']


def test_distant_future_yard_maneuver_does_not_block_oneway_departure():
    from expanded_coordination import ExpandedCoordinator
    p=Protection({'main':3000,'yard':1000},{},length=100)
    e=Engine(p,0,rolling_parts=set(p.lengths))
    e.rolling=ExpandedRolling(e,set(p.lengths),{'departing','yard_later'})
    e.coordinator=ExpandedCoordinator(e,{'departing','yard_later'},directions={'main':{1}})
    yard_phases=[dict(segments=[seg('yard',100,1000),seg('main',2500,500)])]
    def yard_later():
        e.coordinator.begin('yard_later',yard_phases)
        e.coordinator.phase('yard_later',0)
        yield Task('expanded_empty:later',[[yard_phases[0]]],5000)
        e.coordinator.end('yard_later')
    def departing():
        yield Task('service:dep:0',[[dict(segments=[seg('main',500,2900)])]],0)
    e.add('yard_later',yard_later(),'yard',100);e.add('departing',departing(),'main',500)
    e.run(400)
    assert 'departing' in e.completed
    assert not e.audit()['occupancy_errors']


def test_direct_berth_reversal_zone_holds_following_arrival_clear_of_departure():
    from expanded_coordination import ExpandedCoordinator
    p=Protection({'main':5000,'out':1000},{},length=100)
    e=Engine(p,0,rolling_parts=set(p.lengths))
    e.rolling=ExpandedRolling(e,set(p.lengths),{'turning','follower'})
    e.coordinator=ExpandedCoordinator(e,{'turning','follower'},directions={'main':{1}},
                                      reversal_spans={'main':[(4700,5000)]})
    def turning():
        yield Task('service:out:0',[[dict(segments=[seg('main',4900,4750),seg('out',0,900)])]],120)
    def follower():
        yield Task('service:in:0',[[dict(segments=[seg('main',4200,4900)])]],0)
    e.add('turning',turning(),'main',4900);e.add('follower',follower(),'main',4200)
    e.run(100)
    assert e.positions['follower']==('main',4200)
    e.run(600)
    assert e.completed=={'turning','follower'}
    assert not e.audit()['occupancy_errors']
    assert not e.check_body_coverage()['unprotected_body_samples']


def test_forward_storage_entry_stays_coupled_so_arriving_train_waits_for_slot_exit():
    from expanded_coordination import ExpandedCoordinator
    p=Protection({'main':3000,'yard':1000,'out':1000},{},length=100)
    e=Engine(p,0,rolling_parts=set(p.lengths))
    e.rolling=ExpandedRolling(e,set(p.lengths),{'arriving','parked'})
    e.coordinator=ExpandedCoordinator(e,{'arriving','parked'},directions={'main':{1}})
    # 'arriving' enters main@2500 going +1 then continues forward (+1) into yard@500.
    # 'parked' sits in yard@500 and must exit backward (-1) through main@2500 to out.
    arr_phases=[
        dict(segments=[seg('main',1500,2500)]),
        dict(segments=[seg('main',2500,3000),seg('yard',0,500)],pause_before_s=10),
    ]
    def arriving():
        e.coordinator.begin('arriving',arr_phases)
        for i,ph in enumerate(arr_phases):
            e.coordinator.phase('arriving',i)
            yield Task('service:arr:0' if i==0 else 'expanded_empty:storage',[[dict(ph,pause_before_s=0)]],
                       0 if i==0 else e.now+ph.get('pause_before_s',0))
        e.coordinator.end('arriving')
    def parked():
        yield Task('expanded_empty:exit',[[dict(segments=[seg('yard',500,0),seg('main',3000,2000),seg('out',0,900)])]],120)
    e.add('parked',parked(),'yard',500);e.add('arriving',arriving(),'main',1500)
    e.run(100)
    assert e.positions['arriving']==('main',1500)
    e.run(1000)
    assert e.completed=={'arriving','parked'}
    assert not e.audit()['occupancy_errors']
    assert not e.check_body_coverage()['unprotected_body_samples']


def test_empty_putin_does_not_stage_on_counterflow_departure_track_against_parked_train():
    from expanded_coordination import ExpandedCoordinator
    p=Protection({'approach':1000,'south_track':1200,'out':1000},{},length=100)
    e=Engine(p,0,rolling_parts=set(p.lengths))
    e.rolling=ExpandedRolling(e,set(p.lengths),{'departing','putin'})
    e.coordinator=ExpandedCoordinator(
        e,{'departing','putin'},
        platforms={'south_track':[400,1000]},
        directions={'south_track':{-1}},
    )
    # 'departing' sits at south_track@1000 and will depart southbound (-1) through 400 to out.
    # 'putin' enters south_track going counterflow (+1) from approach to south_track@1000.
    # It must wait on approach rather than staging at counterflow platform south_track@400.
    def departing():
        yield Task('service:dep:0',[[dict(segments=[seg('south_track',1000,0),seg('out',0,900)])]],150)
    def putin():
        yield Task('expanded_empty:putin',[[dict(segments=[seg('approach',100,1000),seg('south_track',0,1000)])]],0)
    e.add('departing',departing(),'south_track',1000)
    e.add('putin',putin(),'approach',100)
    e.run(120)
    assert e.positions['putin'][0]=='approach'
    e.run(1000)
    assert e.completed=={'departing','putin'}
    assert not e.audit()['occupancy_errors']
    assert not e.check_body_coverage()['unprotected_body_samples']


def test_empty_storage_does_not_stage_on_twoway_track_or_reversal_span():
    from expanded_coordination import ExpandedCoordinator
    p=Protection({'approach':2000,'middle':2000,'yard':600,'out':1000},{},length=100)
    e=Engine(p,0,rolling_parts=set(p.lengths))
    e.rolling=ExpandedRolling(e,set(p.lengths),{'entering','exiting'})
    e.coordinator=ExpandedCoordinator(
        e,{'entering','exiting'},
        platforms={'approach':[500,1500],'middle':[1000]},
        directions={'approach':{1},'middle':{-1,1}},
        traffic_directions={'approach':{1},'middle':{-1,1}},
        reversal_spans={'approach':[(1400,2000)]},
    )
    # 'entering' runs approach -> middle (two-way) -> yard@400.
    # It must NOT stage at approach@1500 (inside reversal_span) or middle@1000 (two-way).
    # So it stages at approach@500 while 'exiting' vacates yard@400 -> middle -> approach@1500 -> out.
    def entering():
        yield Task('expanded_empty:storage:yard:slot1',[[dict(segments=[
            seg('approach',100,2000),seg('middle',0,2000),seg('yard',0,400)
        ])]],0)
    def exiting():
        yield Task('expanded_empty:yard:slot1:departure:x',[[dict(segments=[
            seg('yard',400,0),seg('middle',2000,0),seg('approach',2000,1450),seg('out',0,900)
        ])]],200)
    e.add('exiting',exiting(),'yard',400)
    e.add('entering',entering(),'approach',100)
    e.run(180)
    assert e.positions['entering'][0]=='approach' and e.positions['entering'][1]<=500.1
    e.run(1500)
    assert e.completed=={'entering','exiting'}
    assert not e.audit()['occupancy_errors']
    assert not e.check_body_coverage()['unprotected_body_samples']


def test_opposing_yard_exit_waits_for_already_moving_empty_train():
    from expanded_coordination import ExpandedCoordinator
    p=Protection({'approach':3000,'lead':600,'yard':500,'out':1000},{},length=100)
    e=Engine(p,0,rolling_parts=set(p.lengths))
    e.rolling=ExpandedRolling(e,set(p.lengths),{'entering','exiting'})
    e.coordinator=ExpandedCoordinator(
        e,{'entering','exiting'},
        platforms={'approach':[800,2200]},
        directions={'approach':{1}},
        traffic_directions={'approach':{1}},
        reversal_spans={'approach':[(2500,3000)]},
    )
    # 'entering' is already moving on approach (past its prefix 800, toward boundary 2200 -> lead -> yard@300).
    # 'exiting' leaves a DIFFERENT yard slot (yard@100 -> lead -> approach counterflow -> out) while 'entering'
    # is mid-leg. opposing_moving_train() must see the moving empty train so they do not lock nose-to-nose.
    def entering():
        yield Task('expanded_empty:storage:yard:slot2',[[dict(segments=[
            seg('approach',100,3000),seg('lead',0,600),seg('yard',0,300)
        ])]],0)
    def exiting():
        yield Task('expanded_empty:yard:slot1:departure:x',[[dict(segments=[
            seg('yard',100,0),seg('lead',600,0),seg('approach',3000,2600),seg('out',0,900)
        ])]],140)
    e.add('entering',entering(),'approach',100)
    e.add('exiting',exiting(),'yard',100)
    e.run(1500)
    assert e.completed=={'entering','exiting'}
    assert not e.audit()['occupancy_errors']
    assert not e.check_body_coverage()['unprotected_body_samples']


def test_isolated_oneway_arrival_does_not_lock_yard_during_dwell():
    from types import SimpleNamespace
    from expanded_baseline import ExpandedBaseline
    from expanded_coordination import ExpandedCoordinator
    p=Protection({'arr':2000,'mid':1000,'dep':2000,'yard':500},{},length=100)
    e=Engine(p,0,rolling_parts=set(p.lengths))
    e.coordinator=ExpandedCoordinator(e,{'v1'},traffic_directions={'arr':{1},'dep':{-1}})
    legs=[dict(segments=[seg('arr',100,1000)]),dict(segments=[seg('arr',1000,1900)])]
    storage_phases=[dict(segments=[seg('arr',1900,1700),seg('mid',0,500)],pause_before_s=120),
                    dict(segments=[seg('mid',500,1000),seg('yard',0,300)],pause_before_s=120)]
    # Case 1: yard exit uses mid -> dep (does NOT touch arr@1900) => uncoupled (returns None)
    exit_isolated=[dict(segments=[seg('yard',300,0),seg('mid',1000,0),seg('dep',0,500)])]
    # Case 2: yard exit uses arr@1900 => stays coupled (returns len(legs)-1)
    exit_shared=[dict(segments=[seg('yard',300,0),seg('arr',1950,1500)])]
    stub=SimpleNamespace(
        engine=e,
        library=SimpleNamespace(
            index={'putin_iso':{'file':'f','kind':'put_in','from_slot':'yard:s1'},
                   'putin_shr':{'file':'f','kind':'put_in','from_slot':'yard:s2'}},
            file=lambda _: {'putin_iso':{'phases':exit_isolated},'putin_shr':{'phases':exit_shared}},
            get=lambda _: {'phases':storage_phases},
        ),
        slot_putins={'yard:s1':['putin_iso'],'yard:s2':['putin_shr']},
        class_rep_vehicle={},
        _slot_exit_resources_cache={},
    )
    stub.slot_exit_resources=lambda sid,v: ExpandedBaseline.slot_exit_resources(stub,sid,v)
    trip={'service':'1','stops':[{'platform':'103N'},{'platform':'102N'},{'platform':'101N'}]}
    assert ExpandedBaseline.terminal_prepare_at(stub,'v1',trip,legs,'A_10:x:storage:yard:s1',is_storage=True) is None
    assert ExpandedBaseline.terminal_prepare_at(stub,'v1',trip,legs,'A_10:x:storage:yard:s2',is_storage=True) == 1


def test_branch_arrival_does_not_park_inside_active_exit_claim_and_reverse():
    from expanded_coordination import ExpandedCoordinator
    p=Protection({'yard':600,'mid':1200,'branch':1000,'far':2000},{},length=100)
    e=Engine(p,0,rolling_parts=set(p.lengths))
    e.rolling=ExpandedRolling(e,set(p.lengths),{'yard_exit','shuttle'})
    e.coordinator=ExpandedCoordinator(
        e,{'yard_exit','shuttle'},
        platforms={'far':[500,1500]},
        directions={'mid':{-1,1},'far':{1}},
        traffic_directions={'mid':{-1,1},'far':{1}},
    )
    # 'yard_exit' leaves yard -> mid(1200..0) -> far@1800 with exit_claim covering mid -> far@500.
    # 'shuttle' arrives from branch -> mid@600 (same -1 direction on mid) then reverses +1 back onto branch.
    # Neither may trap the other nose-to-nose on mid.
    def yard_exit():
        yield Task('expanded_empty:yard_exit',[[dict(segments=[
            seg('yard',100,600),seg('mid',1200,0),seg('far',0,1800)
        ])]],0)
    def shuttle():
        yield Task('service:shuttle_in:0',[[dict(segments=[seg('branch',800,0),seg('mid',700,500)])]],20)
        yield Task('service:shuttle_out:0',[[dict(segments=[seg('mid',500,700),seg('branch',0,800)])]],e.now+10)
    e.add('yard_exit',yard_exit(),'yard',100)
    e.add('shuttle',shuttle(),'branch',800)
    e.run(1200)
    assert e.completed=={'yard_exit','shuttle'}
    assert not e.audit()['occupancy_errors']
    assert not e.check_body_coverage()['unprotected_body_samples']


def test_service_boundary_approach_waits_for_opposing_claimed_empty_move():
    from expanded_coordination import ExpandedCoordinator
    p=Protection({'approach':2000,'branch':1000,'yard':600,'far':2000},{},length=100)
    e=Engine(p,0,rolling_parts=set(p.lengths))
    e.rolling=ExpandedRolling(e,set(p.lengths),{'svc','putin'})
    e.coordinator=ExpandedCoordinator(
        e,{'svc','putin'},
        platforms={'far':[1000]},
        directions={'approach':{-1},'far':{1}},
        traffic_directions={'approach':{-1},'far':{1}},
    )
    # 'putin' starts a 2-phase move: yard -> approach(+1 counterflow) -> far@1500.
    # While 'putin' holds its claim, 'svc' (service leg with boundary on approach before branch)
    # must wait instead of advancing onto approach nose-to-nose against 'putin'.
    phases=[
        dict(segments=[seg('yard',100,400)]),
        dict(segments=[seg('yard',400,600),seg('approach',0,2000),seg('far',0,1500)],pause_before_s=30),
    ]
    def putin():
        e.coordinator.begin('putin',phases)
        for i,ph in enumerate(phases):
            e.coordinator.phase('putin',i)
            yield Task('expanded_empty:putin',[[dict(ph,pause_before_s=0)]],e.now+ph.get('pause_before_s',0))
        e.coordinator.end('putin')
    def svc():
        yield Task('service:s:0',[[dict(segments=[seg('approach',1800,0),seg('branch',0,800)])]],15)
    e.add('putin',putin(),'yard',100)
    e.add('svc',svc(),'approach',1800)
    e.run(1200)
    assert e.completed=={'svc','putin'}
    assert not e.audit()['occupancy_errors']
    assert not e.check_body_coverage()['unprotected_body_samples']


def test_long_empty_departure_ahead_of_follower_can_vacate_its_own_berth():
    from expanded_coordination import ExpandedCoordinator
    p=Protection({'main':5000},{},length=100)
    e=Engine(p,0,rolling_parts={'main'})
    e.rolling=ExpandedRolling(e,{'main'},{'leader','follower'})
    e.coordinator=ExpandedCoordinator(
        e,{'leader','follower'},
        platforms={'main':[2500,4000]},
        directions={'main':{1}},
        traffic_directions={'main':{1}},
    )
    # 'follower' claims leader's current berth (main@900) from behind while 'leader'
    # starts a long empty move departing forward from main@900 -> main@4500.
    def follower():
        yield Task('expanded_empty:follow',[[dict(segments=[seg('main',200,900)])]],0)
    def leader():
        yield Task('expanded_empty:depart',[[dict(segments=[seg('main',900,4500)])]],30)
    e.add('leader',leader(),'main',900)
    e.add('follower',follower(),'main',200)
    e.run(1000)
    assert e.completed=={'leader','follower'}
    assert not e.audit()['occupancy_errors']
    assert not e.check_body_coverage()['unprotected_body_samples']


def test_long_empty_protects_mid_journey_twoway_express_track():
    from expanded_coordination import ExpandedCoordinator
    p=Protection({'approach':2000,'mid':3000,'far':2000,'out':1000},{},length=100)
    e=Engine(p,0,rolling_parts=set(p.lengths))
    e.rolling=ExpandedRolling(e,set(p.lengths),{'empty','express'})
    e.coordinator=ExpandedCoordinator(
        e,{'empty','express'},
        platforms={'approach':[800],'far':[1200]},
        directions={'approach':{1},'mid':{-1,1},'far':{1}},
        traffic_directions={'approach':{1},'mid':{-1,1},'far':{1}},
    )
    # 'empty' traverses two-way 'mid' in the middle of a long leg (between prefix approach@800 and boundary far@1200)
    # while 'express' runs opposite on 'mid' and exits onto 'out'. DirectionProtection must protect 'mid' so they
    # do not meet nose-to-nose.
    def empty():
        yield Task('expanded_empty:long_mid',[[dict(segments=[
            seg('approach',100,2000),seg('mid',0,3000),seg('far',0,1800)
        ])]],0)
    def express():
        yield Task('service:exp:0',[[dict(segments=[seg('mid',2800,0),seg('out',0,800)])]],220)
    e.add('empty',empty(),'approach',100)
    e.add('express',express(),'mid',2800)
    e.run(1500)
    assert e.completed=={'empty','express'}
    assert not e.audit()['occupancy_errors']
    assert not e.check_body_coverage()['unprotected_body_samples']


def test_long_empty_stops_clear_of_opposing_reversal_claim_ahead():
    from expanded_coordination import ExpandedCoordinator
    p=Protection({'main':5000,'pocket':600},{},length=100)
    e=Engine(p,0,rolling_parts=set(p.lengths))
    e.rolling=ExpandedRolling(e,set(p.lengths),{'reversing','passing'})
    e.coordinator=ExpandedCoordinator(
        e,{'reversing','passing'},
        platforms={'main':[800,4200]},
        directions={'main':{1}},
        traffic_directions={'main':{1}},
    )
    # 'reversing' finishes phase 0 at main@2500 and holds a coordinator claim for phase 1 reversing
    # backward on main (2500 -> 2300) into pocket. 'passing' is mid-leg on main (between prefix 800
    # and boundary 4200) and must stop clear of 2300 so 'reversing' can back into pocket.
    rev_phases=[
        dict(segments=[seg('main',2000,2500)]),
        dict(segments=[seg('main',2500,2300),seg('pocket',0,400)],pause_before_s=120),
    ]
    def reversing():
        e.coordinator.begin('reversing',rev_phases)
        for i,ph in enumerate(rev_phases):
            e.coordinator.phase('reversing',i)
            yield Task('expanded_empty:rev',[[dict(ph,pause_before_s=0)]],e.now+ph.get('pause_before_s',0))
        e.coordinator.end('reversing')
    def passing():
        yield Task('expanded_empty:pass',[[dict(segments=[seg('main',100,4800)])]],0)
    e.add('reversing',reversing(),'main',2000)
    e.add('passing',passing(),'main',100)
    e.run(1500)
    assert e.completed=={'reversing','passing'}
    assert not e.audit()['occupancy_errors']
    assert not e.check_body_coverage()['unprotected_body_samples']


def test_reversible_corridor_waits_for_opposing_express_to_drain():
    from expanded_coordination import ExpandedCoordinator
    p=Protection({'north':1000,'mid':5000,'south_in':1000,'south_out':1000,'north_out':1000},{},length=100)
    e=Engine(p,0,rolling_parts=set(p.lengths))
    e.rolling=ExpandedRolling(e,set(p.lengths),{'sb_exp','nb_exp'})
    e.coordinator=ExpandedCoordinator(
        e,{'sb_exp','nb_exp'},
        directions={'mid':{-1,1},'south_in':{1},'south_out':{-1}},
        traffic_directions={'mid':{-1,1},'south_in':{1},'south_out':{-1}},
    )
    # 'sb_exp' is already mid-corridor on two-way 'mid' at 2500 heading -1 (2500 -> 200 -> south_out).
    # 'nb_exp' wants to enter 'mid' at 200 from south_in to run +1 (200 -> 2500 -> 4800 -> north_out).
    # With corridor_entries registered, 'nb_exp' waits on south_in until 'sb_exp' exits 'mid'.
    e.coordinator.corridor_entries['service:nb:0']=('mid',200,4800,1)
    def sb_exp():
        yield Task('service:sb:0',[[dict(segments=[seg('mid',2500,200)])]],60)
        yield Task('service:sb:1',[[dict(segments=[seg('mid',200,0),seg('south_out',0,800)])]],e.now+10)
    def nb_exp():
        yield Task('service:nb:0',[[dict(segments=[seg('south_in',200,1000),seg('mid',0,200)])]],0)
        yield Task('service:nb:1',[[dict(segments=[seg('mid',200,2500)])]],e.now+10)
        yield Task('service:nb:2',[[dict(segments=[seg('mid',2500,5000),seg('north_out',0,800)])]],e.now+10)
    e.add('sb_exp',sb_exp(),'mid',2500)
    e.add('nb_exp',nb_exp(),'south_in',200)
    e.run(120)
    assert e.positions['nb_exp'][0]=='south_in'
    e.run(2000)
    assert e.completed=={'sb_exp','nb_exp'}
    assert not e.audit()['occupancy_errors']
    assert not e.check_body_coverage()['unprotected_body_samples']


def test_side_pocket_exit_priority_holds_approaching_train_at_previous_stop():
    from expanded_coordination import ExpandedCoordinator
    groups={'junc':dict(parts=['pocket'],mainline_intervals_m={'main':[1200,1400]})}
    p=Protection({'main':3000,'pocket':400,'yard':600},groups,length=100)
    e=Engine(p,0,rolling_parts=set(p.lengths))
    e.rolling=ExpandedRolling(e,set(p.lengths),{'approaching','pocket_train'})
    e.coordinator=ExpandedCoordinator(
        e,{'approaching','pocket_train'},
        directions={'main':{1}},
        traffic_directions={'main':{1}},
    )
    # 'pocket_train' sits in side pocket (touching junction group 'junc') and will exit onto main -> yard
    # in 60s. 'approaching' on main must yield at main@500 instead of pulling up to block 'junc'.
    def pocket_train():
        yield Task('expanded_empty:exit_pocket',[[dict(segments=[seg('pocket',150,400),seg('main',1250,1450),seg('yard',0,400)])]],60)
    def approaching():
        yield Task('service:arr:0',[[dict(segments=[seg('main',500,2500)])]],0)
    e.add('pocket_train',pocket_train(),'pocket',150)
    e.add('approaching',approaching(),'main',500)
    e.run(1200)
    assert e.completed=={'approaching','pocket_train'}
    assert not e.audit()['occupancy_errors']
    assert not e.check_body_coverage()['unprotected_body_samples']


def test_storage_move_waits_behind_train_arriving_at_terminal_reversal_berth():
    from expanded_coordination import ExpandedCoordinator
    p=Protection({'main':3000,'yard':600,'out':1000},{},length=100)
    e=Engine(p,0,rolling_parts=set(p.lengths))
    e.rolling=ExpandedRolling(e,set(p.lengths),{'turning','storage'})
    e.coordinator=ExpandedCoordinator(
        e,{'turning','storage'},
        platforms={'main':[800,1800,2500]},
        directions={'main':{1}},
        traffic_directions={'main':{1}},
        reversal_spans={'main':[(2300,2600)]},
    )
    # 'turning' arrives at terminal reversal berth main@2500 then reverses back (2500 -> 2350 -> out).
    # 'storage' follows behind on main heading past 2500 into yard@400 and must wait at 1800 until
    # 'turning' completes its reversal instead of pulling up behind it and blocking its reverse.
    def turning():
        yield Task('service:t_in:0',[[dict(segments=[seg('main',1800,2500)])]],0)
        yield Task('service:t_out:0',[[dict(segments=[seg('main',2500,2350),seg('out',0,800)])]],e.now+30)
    def storage():
        yield Task('expanded_empty:storage:yard:s1',[[dict(segments=[seg('main',200,3000),seg('yard',0,400)])]],5)
    e.add('turning',turning(),'main',1800)
    e.add('storage',storage(),'main',200)
    e.run(1500)
    assert e.completed=={'turning','storage'}
    assert not e.audit()['occupancy_errors']
    assert not e.check_body_coverage()['unprotected_body_samples']


def test_leading_empty_clears_reversal_span_ahead_of_following_service():
    from expanded_coordination import ExpandedCoordinator
    p=Protection({'main':3500,'yard':600},{},length=100)
    e=Engine(p,0,rolling_parts=set(p.lengths))
    e.rolling=ExpandedRolling(e,set(p.lengths),{'leader_empty','follower_svc'})
    e.coordinator=ExpandedCoordinator(
        e,{'leader_empty','follower_svc'},
        platforms={'main':[600,2600,3200]},
        directions={'main':{1}},
        traffic_directions={'main':{1}},
        reversal_spans={'main':[(2500,2750)]},
    )
    # 'leader_empty' is ahead of 'follower_svc' on main heading through a mid-leg reversal span
    # (2500..2750) toward yard, while 'follower_svc' approaches main@2600 from behind.
    # DirectionProtection must let 'leader_empty' continue forward out of 'follower_svc's way.
    def leader_empty():
        yield Task('expanded_empty:pass_rev',[[dict(segments=[seg('main',2200,3500),seg('yard',0,400)])]],0)
    def follower_svc():
        yield Task('service:f_in:0',[[dict(segments=[seg('main',1800,2600)])]],0)
    e.add('leader_empty',leader_empty(),'main',2200)
    e.add('follower_svc',follower_svc(),'main',1800)
    e.run(1500)
    assert e.completed=={'leader_empty','follower_svc'}
    assert not e.audit()['occupancy_errors']
    assert not e.check_body_coverage()['unprotected_body_samples']


def test_claim_pieces_release_cleared_track_behind_moving_train():
    from expanded_coordination import ExpandedCoordinator
    p=Protection({'main':5000,'branch_in':800,'branch_out':800},{},length=100)
    e=Engine(p,0,rolling_parts=set(p.lengths))
    e.rolling=ExpandedRolling(e,set(p.lengths),{'mover','crosser','blocker'})
    e.coordinator=ExpandedCoordinator(
        e,{'mover','crosser','blocker'},
        platforms={'main':[400,4500]},
        directions={'main':{1},'branch_in':{-1},'branch_out':{-1}},
        traffic_directions={'main':{1},'branch_in':{-1},'branch_out':{-1}},
    )
    # 'mover' holds a claim on main 400 -> 4500 and is stopped near 4100 behind 'blocker'
    # at 4500. 'crosser' needs to cross main counterflow at 1200 -> 800 (3km behind mover's tail).
    # Because mover already vacated 800..1200, crosser must be allowed through without waiting.
    def blocker():
        yield Task('service:blk:0',[[dict(segments=[seg('main',4500,4800)])]],900)
    def mover():
        yield Task('expanded_empty:move',[[dict(segments=[seg('main',400,4500)])]],0)
    def crosser():
        yield Task('expanded_empty:cross',[[dict(segments=[seg('branch_in',200,700),seg('main',1200,800),seg('branch_out',0,600)])]],300)
    e.add('blocker',blocker(),'main',4500)
    e.add('mover',mover(),'main',400)
    e.add('crosser',crosser(),'branch_in',200)
    e.run(600)
    assert 'crosser' in e.completed
    e.run(1500)
    assert e.completed=={'mover','crosser','blocker'}
    assert not e.audit()['occupancy_errors']
    assert not e.check_body_coverage()['unprotected_body_samples']


def test_upstream_opposing_denial_does_not_freeze_unrelated_merge_queue():
    from expanded_coordination import ExpandedCoordinator
    p=Protection({'west':2000,'astoria':2000,'side':800},{},length=100)
    e=Engine(p,0,rolling_parts=set(p.lengths))
    e.rolling=ExpandedRolling(e,set(p.lengths),{'opp','remote','local'})
    e.coordinator=ExpandedCoordinator(
        e,{'opp','remote','local'},
        platforms={'west':[400],'astoria':[400,1500]},
        directions={'west':{1},'astoria':{1}},
        traffic_directions={'west':{1},'astoria':{1}},
    )
    # 'remote' wants astoria@1500, but is blocked upstream on 'west' by 'opp' moving opposite.
    # 'local' already on 'astoria' wanting astoria@1500 must NOT be frozen by earlier_merge_request(remote).
    def opp():
        yield Task('expanded_empty:opp',[[dict(segments=[seg('west',1800,1000),seg('side',0,600)])]],0)
    def remote():
        yield Task('expanded_empty:rem',[[dict(segments=[seg('west',400,2000),seg('astoria',0,1500)])]],5)
    def local():
        yield Task('service:loc:0',[[dict(segments=[seg('astoria',400,1500)])]],15)
        yield Task('service:loc:1',[[dict(segments=[seg('astoria',1500,1900)])]],e.now+30)
    e.add('opp',opp(),'west',1800)
    e.add('remote',remote(),'west',400)
    e.add('local',local(),'astoria',400)
    e.run(250)
    assert 'local' in e.completed
    e.run(1200)
    assert e.completed=={'opp','remote','local'}
    assert not e.audit()['occupancy_errors']
    assert not e.check_body_coverage()['unprotected_body_samples']


def test_same_direction_express_trains_follow_on_twoway_track_to_oneway_stop():
    from expanded_coordination import ExpandedCoordinator
    p=Protection({'north':1200,'mid':4500,'south':1200,'south_nb':1000},{},length=100)
    e=Engine(p,0,rolling_parts=set(p.lengths))
    e.rolling=ExpandedRolling(e,set(p.lengths),{'exp1','exp2','nb_opp'})
    e.coordinator=ExpandedCoordinator(
        e,{'exp1','exp2','nb_opp'},
        platforms={'north':[900,300],'south':[800,200],'south_nb':[500]},
        directions={'north':{-1},'mid':{-1,1},'south':{-1},'south_nb':{1}},
        traffic_directions={'north':{-1},'mid':{-1,1},'south':{-1},'south_nb':{1}},
    )
    # Two southbound express trains traverse two-way 'mid' (4.5km) ending on one-way 'south@800'.
    # 'exp2' must enter 'mid' behind 'exp1' while 'exp1' is still mid-track (not serialized 1-at-a-time),
    # while opposing 'nb_opp' waits on 'south_nb' until both clear 'mid'.
    def exp1():
        yield Task('service:e1:0',[[dict(segments=[seg('north',300,0),seg('mid',4500,0),seg('south',1200,800)])]],0)
        yield Task('service:e1:1',[[dict(segments=[seg('south',800,200)])]],e.now+20)
    def exp2():
        yield Task('service:e2:0',[[dict(segments=[seg('north',900,300)])]],0)
        yield Task('service:e2:1',[[dict(segments=[seg('north',300,0),seg('mid',4500,0),seg('south',1200,800)])]],e.now+20)
    def nb_opp():
        yield Task('expanded_empty:nb',[[dict(segments=[seg('south_nb',500,1000),seg('mid',0,4400)])]],150)
    e.add('exp1',exp1(),'north',300)
    e.add('exp2',exp2(),'north',900)
    e.add('nb_opp',nb_opp(),'south_nb',500)
    e.run(140)
    assert e.positions['exp1'][0]=='mid'
    assert e.positions['exp2'][0]=='mid'
    e.run(1500)
    assert e.completed=={'exp1','exp2','nb_opp'}
    assert not e.audit()['occupancy_errors']
    assert not e.check_body_coverage()['unprotected_body_samples']


def test_service_approach_stops_clear_of_terminal_reversal_span():
    from expanded_coordination import ExpandedCoordinator
    p=Protection({'approach':600,'term':300,'exit_track':600},{},length=100)
    e=Engine(p,0,rolling_parts=set(p.lengths))
    e.rolling=ExpandedRolling(e,set(p.lengths),{'arriving','departing'})
    e.coordinator=ExpandedCoordinator(
        e,{'arriving','departing'},
        platforms={'approach':[100],'term':[150]},
        directions={'approach':{1},'term':{-1,1},'exit_track':{-1}},
        traffic_directions={'approach':{1},'term':{-1,1},'exit_track':{-1}},
        reversal_spans={'approach':[(300,600)]},
    )
    # 'departing' sits at terminal 'term@150' and will reverse back out onto 'approach' (580 -> 350 -> exit_track).
    # 'arriving' on 'approach' (100 -> 580 -> term@150) must wait at approach@100 instead of pulling into
    # the reversal span (300..600) and deadlocking 'departing'.
    def departing():
        yield Task('service:dep:0',[[dict(segments=[seg('term',150,250),seg('approach',580,350),seg('exit_track',500,100)])]],40)
    def arriving():
        yield Task('service:arr:0',[[dict(segments=[seg('approach',100,580),seg('term',250,150)])]],0)
    e.add('departing',departing(),'term',150)
    e.add('arriving',arriving(),'approach',100)
    e.run(1000)
    assert e.completed=={'arriving','departing'}
    assert not e.audit()['occupancy_errors']
    assert not e.check_body_coverage()['unprotected_body_samples']


def test_trailing_train_cannot_steal_destination_claim_from_rolling_leader():
    from expanded_coordination import ExpandedCoordinator
    p=Protection({'approach':2000,'term':1000,'out':1000},{},length=100)
    e=Engine(p,0,rolling_parts=set(p.lengths))
    e.rolling=ExpandedRolling(e,set(p.lengths),{'leader','trailer'})
    e.coordinator=ExpandedCoordinator(
        e,{'leader','trailer'},
        platforms={'approach':[400,1200],'term':[500]},
        directions={'approach':{1},'term':{-1,1},'out':{-1}},
        traffic_directions={'approach':{1},'term':{-1,1},'out':{-1}},
    )
    # 'leader' is rolling forward along 'approach' (1200 -> 2000 -> term@500) before reaching its
    # boundary near 1900. 'trailer' behind it at 400 (with a reversing phase 1 at term@500) must not
    # steal the claim on term@500 while 'leader' is physically ahead of it on 'approach'.
    def leader():
        yield Task('service:ldr:0',[[dict(segments=[seg('approach',1200,2000),seg('term',0,500)])]],0)
        yield Task('service:ldr:1',[[dict(segments=[seg('term',500,0),seg('out',0,900)])]],e.now+30)
    trailer_phases=[
        dict(segments=[seg('approach',400,2000),seg('term',0,500)]),
        dict(segments=[seg('term',500,0),seg('out',0,500)],pause_before_s=30),
    ]
    def trailer():
        e.coordinator.begin('trailer',trailer_phases)
        for i,ph in enumerate(trailer_phases):
            e.coordinator.phase('trailer',i)
            yield Task('expanded_empty:trl',[[dict(ph,pause_before_s=0)]],e.now+ph.get('pause_before_s',0))
        e.coordinator.end('trailer')
    e.add('leader',leader(),'approach',1200)
    e.add('trailer',trailer(),'approach',400)
    e.run(1200)
    assert e.completed=={'leader','trailer'}
    assert not e.audit()['occupancy_errors']
    assert not e.check_body_coverage()['unprotected_body_samples']


def test_mid_leg_crossover_reversal_span_does_not_serialize_express_corridor():
    from expanded_coordination import ExpandedCoordinator
    p=Protection({'express':6000},{},length=100)
    e=Engine(p,0,rolling_parts={'express'})
    e.rolling=ExpandedRolling(e,{'express'},{'t1','t2'})
    e.coordinator=ExpandedCoordinator(
        e,{'t1','t2'},
        platforms={'express':[500,5500]},
        directions={'express':{1}},
        traffic_directions={'express':{1}},
        reversal_spans={'express':[(2000,2500)]},
    )
    # A mid-leg counterflow crossover (2000..2500) on a 5km one-way express track must not
    # serialize same-direction express trains 1-at-a-time between 500 and 5500 when no train
    # is reversing there.
    def t1():
        yield Task('service:t1:0',[[dict(segments=[seg('express',500,5500)])]],0)
        yield Task('service:t1:1',[[dict(segments=[seg('express',5500,5900)])]],e.now+20)
    def t2():
        yield Task('service:t2:0',[[dict(segments=[seg('express',200,5500)])]],60)
    e.add('t1',t1(),'express',500)
    e.add('t2',t2(),'express',200)
    # Start t2 after t1 clears 500; t2 must depart well before t1 reaches 5500 (~300s).
    e.run(140)
    assert e.positions['t1'][1]>1500
    assert e.positions['t2'][1]>600
    e.run(800)
    assert e.completed=={'t1','t2'}
    assert not e.audit()['occupancy_errors']
    assert not e.check_body_coverage()['unprotected_body_samples']


def test_opposing_approach_stops_before_junction_covering_claimed_cell():
    from expanded_coordination import ExpandedCoordinator
    # Switch on 'main' at 1150..1180 creates a junction window overlapping the opposing
    # reversal entry cell near 1200..1300. 'runner' approaching at speed must stop BEFORE
    # the junction window so it does not acquire and hold 'reverser's claimed cell.
    p=Protection({'main':2400,'siding':600},{'sw':dict(parts=[],mainline_intervals_m={'main':(1150,1180)})},length=100)
    e=Engine(p,0,rolling_parts=set(p.lengths))
    e.rolling=ExpandedRolling(e,set(p.lengths),{'runner','reverser'})
    e.coordinator=ExpandedCoordinator(
        e,{'runner','reverser'},
        platforms={'main':[200,1800,2200]},
        directions={'main':{1},'siding':{1}},
        traffic_directions={'main':{1},'siding':{1}},
        reversal_spans={'main':[(1180,1450)]},
    )
    def runner():
        yield Task('expanded_empty:run',[[dict(segments=[seg('main',200,1800)])]],0)
    rev_phases=[
        dict(segments=[seg('siding',100,600),seg('main',1400,1220)]),
        dict(segments=[seg('main',1220,2200)],pause_before_s=20),
    ]
    def reverser():
        e.coordinator.begin('reverser',rev_phases)
        for i,ph in enumerate(rev_phases):
            e.coordinator.phase('reverser',i)
            yield Task('expanded_empty:rev',[[dict(ph,pause_before_s=0)]],e.now+ph.get('pause_before_s',0))
        e.coordinator.end('reverser')
    e.add('runner',runner(),'main',200)
    e.add('reverser',reverser(),'siding',100)
    e.run(1200)
    assert e.completed=={'runner','reverser'}
    assert not e.audit()['occupancy_errors']
    assert not e.check_body_coverage()['unprotected_body_samples']


def test_bidirectional_non_service_track_prevents_opposing_empty_deadlock():
    from expanded_coordination import ExpandedCoordinator
    p=Protection({'south_a':1200,'south_b':1200,'mid':3000,'north_a':1200,'north_b':1200},{},length=100)
    e=Engine(p,0,rolling_parts=set(p.lengths))
    e.rolling=ExpandedRolling(e,set(p.lengths),{'nb','sb'})
    e.coordinator=ExpandedCoordinator(
        e,{'nb','sb'},
        platforms={'south_a':[300,800],'south_b':[300,800],'north_a':[300,800],'north_b':[300,800]},
        directions={'south_a':{1},'south_b':{-1},'north_a':{1},'north_b':{-1}},
        traffic_directions={'south_a':{1},'south_b':{-1},'north_a':{1},'north_b':{-1},'mid':{-1,1}},
    )
    def nb():
        yield Task('expanded_empty:nb',[[dict(segments=[seg('south_a',300,1200),seg('mid',0,3000),seg('north_a',0,800)])]],0)
    def sb():
        yield Task('expanded_empty:sb',[[dict(segments=[seg('north_b',800,0),seg('mid',3000,0),seg('south_b',1200,300)])]],10)
    e.add('nb',nb(),'south_a',300)
    e.add('sb',sb(),'north_b',800)
    e.run(1500)
    assert e.completed=={'nb','sb'}
    assert not e.audit()['occupancy_errors']
    assert not e.check_body_coverage()['unprotected_body_samples']


def test_long_oneway_express_empty_approach_advances_staging_past_earlier_reversal_span():
    from expanded_coordination import ExpandedCoordinator
    from physical_core import Route
    from types import SimpleNamespace
    p=Protection({'express':15000},{},length=100)
    e=Engine(p,0,rolling_parts={'express'})
    e.rolling=ExpandedRolling(e,{'express'},{'putin'})
    coord=ExpandedCoordinator(
        e,{'putin'},
        platforms={'express':[9400]},
        directions={'express':{1}},
        traffic_directions={'express':{1}},
        reversal_spans={'express':[(5200,5900),(14400,14750)]},
    )
    route=Route([seg('express',5300,14650)],p,'putin')
    boundary,_,_=coord.scope(route,SimpleNamespace(label='expanded_empty:putin'))
    # Reversal span (5200, 5900) behind the 9400 platform must not block staging
    # from advancing near the 14400 terminal reversal span.
    assert boundary > (9400 - 5300) + 4000
    assert boundary < (14400 - 5300)


def test_direction_claim_releases_cleared_track_behind_moving_train():
    from expanded_coordination import ExpandedCoordinator
    p=Protection({'main':5000,'siding':800},{},length=100)
    e=Engine(p,0,rolling_parts=set(p.lengths))
    e.rolling=ExpandedRolling(e,set(p.lengths),{'leader','blocker','crosser'})
    e.coordinator=ExpandedCoordinator(
        e,{'leader','blocker','crosser'},
        platforms={'main':[300,4500]},
        directions={'main':{1},'siding':{-1}},
        traffic_directions={'main':{1},'siding':{-1}},
        reversal_spans={'main':[(1000,3200)]},
    )
    # 'leader' traverses reversal span 1000..3200 and stops near 3150 behind 'blocker'
    # at 3400 (tail still touching end of 1000..3200). 'crosser' entering counterflow at
    # 2200 -> 1400 (1km behind leader's tail) must not be blocked by leader's direction claim.
    def blocker():
        yield Task('service:blk:0',[[dict(segments=[seg('main',3400,4900)])]],900)
    def leader():
        yield Task('expanded_empty:ldr',[[dict(segments=[seg('main',300,4500)])]],0)
    def crosser():
        yield Task('expanded_empty:x',[[dict(segments=[seg('siding',700,0),seg('main',2200,1400)])]],300)
    e.add('blocker',blocker(),'main',3400)
    e.add('leader',leader(),'main',300)
    e.add('crosser',crosser(),'siding',700)
    e.run(600)
    assert 'crosser' in e.completed
    e.run(1500)
    assert e.completed=={'leader','blocker','crosser'}
    assert not e.audit()['occupancy_errors']
    assert not e.check_body_coverage()['unprotected_body_samples']


def test_empty_move_does_not_stage_on_twoway_track_exit_platform():
    from expanded_coordination import ExpandedCoordinator
    from physical_core import Route
    from types import SimpleNamespace
    p=Protection({'main':3000,'opp':1000},{},length=100)
    e=Engine(p,0,rolling_parts=set(p.lengths))
    e.rolling=ExpandedRolling(e,set(p.lengths),{'putin'})
    coord=ExpandedCoordinator(
        e,{'putin'},
        platforms={'main':[500,1500,2200]},
        directions={'main':{-1},'opp':{1}},
        traffic_directions={'main':{-1},'opp':{1}},
        twoway_exit_platforms={'main':[1500]},
    )
    route=Route([seg('main',2800,1200),seg('opp',1000,200)],p,'putin')
    boundary,_,_=coord.scope(route,SimpleNamespace(label='expanded_empty:putin'))
    # Must stage at 2200 (d=600) instead of the two-way exit platform at 1500 (d=1300).
    assert abs(boundary - (2800 - 2200)) < 1e-6


def test_oneway_mainline_yields_to_waiting_crossing_maneuver():
    from expanded_coordination import ExpandedCoordinator
    p=Protection({'main':3000,'branch':800,'pocket':600},{},length=100)
    e=Engine(p,0,rolling_parts=set(p.lengths))
    e.rolling=ExpandedRolling(e,set(p.lengths),{'m1','m2','crosser'})
    e.coordinator=ExpandedCoordinator(
        e,{'m1','m2','crosser'},
        platforms={'main':[300,1500,2700],'branch':[200]},
        directions={'main':{1},'branch':{1},'pocket':{1}},
        traffic_directions={'main':{1},'branch':{1},'pocket':{1}},
    )
    # 'm1' is already crossing main@1500 while 'crosser' arrives from 'branch' needing
    # to stop/reverse on main@1500 -> pocket. 'm2' behind 'm1' at main@300 must yield at 300
    # until 'crosser' gets its turn instead of starving 'crosser' indefinitely.
    def m1():
        yield Task('service:m1:0',[[dict(segments=[seg('main',1200,2700)])]],0)
    def m2():
        yield Task('service:m2:0',[[dict(segments=[seg('main',300,2500)])]],20)
    crosser_phases=[
        dict(segments=[seg('branch',200,800),seg('main',1600,1500)]),
        dict(segments=[seg('main',1500,1650),seg('pocket',0,400)],pause_before_s=20),
    ]
    def crosser():
        e.coordinator.begin('crosser',crosser_phases)
        for i,ph in enumerate(crosser_phases):
            e.coordinator.phase('crosser',i)
            yield Task('expanded_empty:x',[[dict(ph,pause_before_s=0)]],e.now+ph.get('pause_before_s',0))
        e.coordinator.end('crosser')
    e.add('m1',m1(),'main',1200)
    e.add('m2',m2(),'main',300)
    e.add('crosser',crosser(),'branch',200)
    e.run(1200)
    assert e.completed=={'m1','m2','crosser'}
    assert not e.audit()['occupancy_errors']
    assert not e.check_body_coverage()['unprotected_body_samples']


def test_branch_arrival_does_not_park_in_active_twoway_direction_claim():
    from expanded_coordination import ExpandedCoordinator
    p=Protection({'east':1000,'mid':3000,'west':1000,'branch_in':1000,'branch_out':1000},{},length=100)
    e=Engine(p,0,rolling_parts=set(p.lengths))
    e.rolling=ExpandedRolling(e,set(p.lengths),{'through','turning'})
    e.coordinator=ExpandedCoordinator(
        e,{'through','turning'},
        platforms={'east':[700],'mid':[1500],'west':[300],'branch_in':[700],'branch_out':[700]},
        directions={'east':{-1},'mid':{-1,1},'west':{-1},'branch_in':{-1},'branch_out':{1}},
        traffic_directions={'east':{-1},'mid':{-1,1},'west':{-1},'branch_in':{-1},'branch_out':{1}},
    )
    # 'through' (empty) claims two-way 'mid' heading westbound (3000 -> 0 -> west@300).
    # 'turning' arrives from side branch 'branch_in' onto mid@1500 (same westbound sign)
    # to reverse eastbound back out onto 'branch_out'. 'turning' must wait on 'branch_in'
    # until 'through' passes mid@1500 so they do not deadlock head-on after 'turning' reverses.
    def through():
        yield Task('expanded_empty:thru',[[dict(segments=[seg('east',700,0),seg('mid',3000,0),seg('west',1000,300)])]],0)
    def turning():
        yield Task('service:m_in:0',[[dict(segments=[seg('branch_in',700,0),seg('mid',1700,1500)])]],50)
        yield Task('service:m_out:0',[[dict(segments=[seg('mid',1500,1700),seg('branch_out',0,700)])]],e.now+30)
    e.add('through',through(),'east',700)
    e.add('turning',turning(),'branch_in',700)
    e.run(1500)
    assert e.completed=={'through','turning'}
    assert not e.audit()['occupancy_errors']
    assert not e.check_body_coverage()['unprotected_body_samples']


def test_branch_arrival_waits_for_long_empty_direction_claim_on_twoway_track():
    from expanded_coordination import ExpandedCoordinator
    p=Protection({'east':1600,'mid':3000,'west':1600,'branch_in':1000,'branch_out':1000},{},length=100)
    e=Engine(p,0,rolling_parts=set(p.lengths))
    e.rolling=ExpandedRolling(e,set(p.lengths),{'through','turning'})
    e.coordinator=ExpandedCoordinator(
        e,{'through','turning'},
        platforms={'east':[1400,500],'mid':[1500],'west':[1100,200],'branch_in':[700],'branch_out':[700]},
        directions={'east':{-1},'mid':{-1,1},'west':{-1},'branch_in':{-1},'branch_out':{1}},
        traffic_directions={'east':{-1},'mid':{-1,1},'west':{-1},'branch_in':{-1},'branch_out':{1}},
    )
    # With intermediate platforms on east/west, 'through' uses a DirectionProtection
    # claim on two-way 'mid'. 'turning' arriving from 'branch_in' to park/reverse at
    # mid@1500 must wait until 'through' passes mid@1500.
    def through():
        yield Task('expanded_empty:thru',[[dict(segments=[seg('east',1400,0),seg('mid',3000,0),seg('west',1600,200)])]],0)
    def turning():
        yield Task('service:m_in:0',[[dict(segments=[seg('branch_in',700,0),seg('mid',1700,1500)])]],80)
        yield Task('service:m_out:0',[[dict(segments=[seg('mid',1500,1700),seg('branch_out',0,700)])]],e.now+30)
    e.add('through',through(),'east',1400)
    e.add('turning',turning(),'branch_in',700)
    e.run(1500)
    assert e.completed=={'through','turning'}
    assert not e.audit()['occupancy_errors']
    assert not e.check_body_coverage()['unprotected_body_samples']


def test_finished_direction_claim_does_not_reclaim_cleared_track():
    """Once a train finishes moving (state is None) with entered=True, active_claim only holds p.held."""
    from expanded_coordination import ExpandedCoordinator
    p=Protection({'main':2000},{},length=100)
    e=Engine(p,0,rolling_parts=set(p.lengths))
    e.rolling=ExpandedRolling(e,set(p.lengths),{'v1','v2'})
    e.coordinator=ExpandedCoordinator(e,{'v1','v2'},directions={'main':{-1,1}},traffic_directions={'main':{-1,1}})
    dp=e.coordinator.direction_protection
    p.park('v1','main',1800)
    e.positions['v1']=('main',1800)
    sec_res=p.interval_resources('main',200,1850)
    claim=dict(vehicle='v1',task=Task('expanded_empty:v1',[[dict(segments=[seg('main',200,1800)])]],0),
               section=dict(start=0.0,end=1600.0,resources=sec_res,hold_resources=sec_res,pieces=[('main',150,1850,1)],twoway=True),
               entered=True)
    cres,_=dp.active_claim(claim)
    assert cres==p.held['v1']&sec_res
    assert ('cell','main',10) not in cres


def test_ahead_of_claim_moving_train_straddling_track_boundary():
    """ahead_of_claim must use route.body_resources(x) for moving trains crossing a track boundary."""
    from expanded_coordination import ExpandedCoordinator
    p=Protection({'a':1000,'b':1000},{},length=100)
    e=Engine(p,0,rolling_parts=set(p.lengths))
    e.rolling=ExpandedRolling(e,set(p.lengths),{'lead','follow'})
    e.coordinator=ExpandedCoordinator(e,{'lead','follow'},directions={'a':{1},'b':{1}},traffic_directions={'a':{1},'b':{1}})
    r_lead=Route([seg('a',800,1000),seg('b',0,400)],p,'lead')
    r_follow=Route([seg('a',200,1000),seg('b',0,400)],p,'follow')
    # Position 'lead' right at the boundary a@990 where p.parked('a', 990) would assert out-of-bounds
    e.positions['lead']=('a',990.0)
    e.rolling.states['lead']=dict(task=Task('service:l:0',[[dict(segments=r_lead.segments)]],0),age=0,route=r_lead,x=190.0,speed=5.0,fraction=1.0,halted=False,expanded=True)
    e.rolling.states['follow']=dict(task=Task('service:f:0',[[dict(segments=r_follow.segments)]],0),age=0,route=r_follow,x=100.0,speed=5.0,fraction=1.0,halted=False,expanded=True)
    assert e.coordinator.ahead_of_claim('lead',[r_lead],'follow',[r_follow]) is True


def test_unentered_direction_claim_released_when_blocked_by_entered_opposing_claim():
    """An unentered DirectionProtection claim must yield to an opposing entered=True claim."""
    from expanded_coordination import ExpandedCoordinator
    p=Protection({'mid':2000},{},length=100)
    e=Engine(p,0,rolling_parts=set(p.lengths))
    e.rolling=ExpandedRolling(e,set(p.lengths),{'entered_v','unentered_v'})
    e.coordinator=ExpandedCoordinator(e,{'entered_v','unentered_v'},directions={'mid':{-1,1}},traffic_directions={'mid':{-1,1}})
    dp=e.coordinator.direction_protection
    p.park('entered_v','mid',600)
    p.park('unentered_v','mid',1800)
    e.positions['entered_v']=('mid',600)
    e.positions['unentered_v']=('mid',1800)
    r_ent=Route([seg('mid',600,1550)],p,'entered_v')
    t_ent=Task('expanded_empty:ent',[[dict(segments=r_ent.segments)]],0)
    e.rolling.states['entered_v']=dict(task=t_ent,age=0,route=r_ent,x=0.0,speed=5.0,fraction=1.0,halted=False,expanded=True)
    r_un=Route([seg('mid',1800,500)],p,'unentered_v')
    t_un=Task('expanded_empty:un',[[dict(segments=r_un.segments)]],0)
    sec_un=p.interval_resources('mid',500,1550)
    dp.claims=[
        dict(vehicle='entered_v',task=t_ent,
             section=dict(start=0.0,end=950.0,resources=r_ent.resources,hold_resources=r_ent.resources,pieces=[('mid',550,1600,1)],twoway=True),
             entered=True),
        dict(vehicle='unentered_v',task=t_un,
             section=dict(start=250.0,end=1300.0,resources=sec_un,hold_resources=sec_un,pieces=[('mid',450,1600,-1)],twoway=True),
             entered=False),
    ]
    e.rolling.states['unentered_v']=dict(task=t_un,age=0,route=r_un,x=0.0,speed=5.0,fraction=1.0,halted=False,expanded=True)
    dp.limit('unentered_v',t_un,r_un,0.0,400.0)
    assert all(c['vehicle']!='unentered_v' for c in dp.claims)


def test_physically_blocks_follows_pending_train_last_denial():
    """_physically_blocks must detect when a pending intermediate-phase train is denied on vehicle."""
    from expanded_coordination import ExpandedCoordinator
    p=Protection({'main':2000},{},length=100)
    e=Engine(p,0,rolling_parts=set(p.lengths))
    e.rolling=ExpandedRolling(e,set(p.lengths),{'main_v','yard_v'})
    e.coordinator=ExpandedCoordinator(e,{'main_v','yard_v'},directions={'main':{1}},traffic_directions={'main':{1}})
    e.coordinator.last_denial['yard_v']=dict(vehicle_id='yard_v',label='expanded_empty:y',reason='parked_opposing_exit',other='main_v',first_s=0.0,last_s=0.0)
    assert e.coordinator._physically_blocks('main_v','yard_v') is True


def test_oneway_mainline_service_does_not_yield_to_unclaimed_parked_empty():
    """A one-way mainline service train must not be blocked by an unclaimed parked expanded_empty train."""
    from expanded_coordination import ExpandedCoordinator
    p=Protection({'main':2000,'yard':500},{},length=100)
    e=Engine(p,0,rolling_parts=set(p.lengths))
    e.rolling=ExpandedRolling(e,set(p.lengths),{'svc','emp'})
    e.coordinator=ExpandedCoordinator(e,{'svc','emp'},directions={'main':{1},'yard':{-1,1}},traffic_directions={'main':{1},'yard':{-1,1}})
    p.park('svc','main',300);e.positions['svc']=('main',300)
    p.park('emp','main',1600);e.positions['emp']=('main',1600)
    t_emp=Task('expanded_empty:emp',[[dict(segments=[seg('main',1600,1200)])]],100)
    e.pending['emp']=(t_emp,100)
    e.pending_routes['emp']=[[Route([seg('main',1600,1200)],p,'emp')]]
    r_svc=Route([seg('main',300,1700)],p,'svc')
    t_svc=Task('service:s:0',[[dict(segments=r_svc.segments)]],0)
    assert e.coordinator.permits('svc',t_svc,[r_svc]) is True


def test_long_twoway_express_empty_stages_at_far_end():
    """Long (>2.5 km) two-way express track must stage at its far end instead of locking a distant yard track."""
    from expanded_coordination import ExpandedCoordinator
    p=Protection({'lead':1000,'exp':6000,'yard_track':1000},{},length=100)
    e=Engine(p,0,rolling_parts=set(p.lengths))
    e.rolling=ExpandedRolling(e,set(p.lengths),{'v1'})
    e.coordinator=ExpandedCoordinator(
        e,{'v1'},
        platforms={'lead':[500]},
        directions={'lead':{1},'exp':{-1,1},'yard_track':{-1}},
        traffic_directions={'lead':{1},'exp':{-1,1},'yard_track':{-1}},
    )
    r=Route([seg('lead',200,1000),seg('exp',0,6000),seg('yard_track',1000,200)],p,'v1')
    t=Task('expanded_empty:long',[[dict(segments=r.segments)]],0)
    boundary,_,_=e.coordinator.scope(r,t)
    assert r.distance-boundary<1500.0


def test_direction_claim_yields_when_claim_holder_is_blocked_on_approaching_train():
    """If claim holder (V0451) is stopped waiting on destination_occupied(V0411), V0411 must be allowed to clear."""
    from expanded_coordination import ExpandedCoordinator
    p=Protection({'mid':2000},{},length=100)
    e=Engine(p,0,rolling_parts=set(p.lengths))
    e.rolling=ExpandedRolling(e,set(p.lengths),{'holder','clearing'})
    e.coordinator=ExpandedCoordinator(e,{'holder','clearing'},directions={'mid':{-1,1}},traffic_directions={'mid':{-1,1}})
    dp=e.coordinator.direction_protection
    p.park('holder','mid',400);e.positions['holder']=('mid',400)
    p.park('clearing','mid',1400);e.positions['clearing']=('mid',1400)
    r_h=Route([seg('mid',400,1500)],p,'holder')
    t_h=Task('expanded_empty:h',[[dict(segments=r_h.segments)]],0)
    e.rolling.states['holder']=dict(task=t_h,age=0,route=r_h,x=0.0,speed=0.0,fraction=1.0,halted=False,expanded=True)
    e.coordinator.last_denial['holder']=dict(vehicle_id='holder',label=t_h.label,reason='destination_occupied',other='clearing',first_s=0.0,last_s=0.0)
    dp.claims=[dict(vehicle='holder',task=t_h,section=dict(start=0.0,end=1100.0,resources=r_h.resources,hold_resources=r_h.resources,pieces=[('mid',350,1550,1)],twoway=True),entered=True)]
    r_c=Route([seg('mid',1400,600)],p,'clearing')
    t_c=Task('service:c:0',[[dict(segments=r_c.segments)]],0)
    lim=dp.limit('clearing',t_c,r_c,0.0,300.0)
    assert lim==r_c.distance
    assert dp.conflicting_claim('clearing',[r_c]) is None


def test_express_empty_with_no_earlier_platforms_stages_at_far_end():
    """Long (>2.5 km) express track with NO earlier platforms (boundary==0) must still stage at its far end."""
    from expanded_coordination import ExpandedCoordinator
    p=Protection({'yard':500,'exp':6200,'turn':400},{},length=100)
    e=Engine(p,0,rolling_parts=set(p.lengths))
    e.rolling=ExpandedRolling(e,set(p.lengths),{'v1'})
    e.coordinator=ExpandedCoordinator(
        e,{'v1'},
        platforms={},  # No intermediate platforms at all -> initial boundary == 0
        directions={'yard':{-1,1},'exp':{-1,1},'turn':{-1,1}},
        traffic_directions={'yard':{-1,1},'exp':{-1,1},'turn':{-1,1}},
    )
    r=Route([seg('yard',300,0),seg('exp',6200,0),seg('turn',400,100)],p,'v1')
    t=Task('expanded_empty:no_plat',[[dict(segments=r.segments)]],0)
    boundary,_,_=e.coordinator.scope(r,t)
    assert boundary>4000.0
    assert r.distance-boundary<1000.0


def test_consecutive_yard_pullouts_follow_without_serializing():
    """Two trains pulling out of the same yard onto a 6 km express track with a far-end reversal must follow within 2 min, not serialize."""
    from expanded_coordination import ExpandedCoordinator
    p=Protection({'y1':400,'y2':400,'exp':6000,'turn':400,'out':1000},{},length=100)
    e=Engine(p,0,rolling_parts=set(p.lengths))
    e.rolling=ExpandedRolling(e,set(p.lengths),{'t1','t2'})
    e.coordinator=ExpandedCoordinator(
        e,{'t1','t2'},
        platforms={},
        directions={'y1':{-1,1},'y2':{-1,1},'exp':{1},'turn':{-1,1},'out':{1}},
        traffic_directions={'y1':{-1,1},'y2':{-1,1},'exp':{1},'turn':{-1,1},'out':{1}},
    )
    def pullout(vid,ypart,start_t,out_end):
        phases=[
            dict(segments=[seg(ypart,200,400),seg('exp',0,6000),seg('turn',0,300)]),
            dict(segments=[seg('turn',300,0),seg('out',0,out_end)],pause_before_s=20),
        ]
        e.coordinator.begin(vid,phases)
        for i,ph in enumerate(phases):
            e.coordinator.phase(vid,i)
            yield Task(f'expanded_empty:{vid}',[[dict(ph,pause_before_s=0)]],start_t if i==0 else e.now+ph.get('pause_before_s',0))
        e.coordinator.end(vid)
    e.add('t1',pullout('t1','y1',0,900),'y1',200)
    e.add('t2',pullout('t2','y2',60,600),'y2',200)
    e.run(2000)
    assert e.completed=={'t1','t2'}
    t2_start=min(m['motion_start_s'] for m in e.moves if m['vehicle_id']=='t2')
    assert t2_start<=180.0, f't2 serialized behind t1: started at {t2_start}s instead of <=180s'
    assert not e.audit()['occupancy_errors']


def test_terminal_reversal_does_not_hold_distant_same_direction_mainline_train():
    """A reversal at a terminal 5 km ahead must NOT block a same-direction one-way mainline train from departing 5 km behind."""
    from expanded_coordination import ExpandedCoordinator
    p=Protection({'main':6000,'rev_out':1000},{},length=100)
    e=Engine(p,0,rolling_parts=set(p.lengths))
    e.rolling=ExpandedRolling(e,set(p.lengths),{'reversing','following'})
    e.coordinator=ExpandedCoordinator(
        e,{'reversing','following'},
        directions={'main':{1},'rev_out':{-1}},
        traffic_directions={'main':{1},'rev_out':{-1}},
    )
    p.park('reversing','main',5500);e.positions['reversing']=('main',5500)
    p.park('following','main',400);e.positions['following']=('main',400)
    r_app=Route([seg('main',5500,5800)],p,'reversing')
    r_rev=Route([seg('main',5800,5600),seg('rev_out',0,600)],p,'reversing')
    t_rev=Task('expanded_empty:rev',[[dict(segments=r_app.segments)]],0)
    e.rolling.states['reversing']=dict(task=t_rev,age=0,route=r_app,x=0.0,speed=5.0,fraction=1.0,halted=False,expanded=True)
    e.coordinator.claims['reversing']=(t_rev,[r_app,r_rev],1)
    r_fol=Route([seg('main',400,5800)],p,'following')
    t_fol=Task('service:f:0',[[dict(segments=r_fol.segments)]],0)
    assert e.coordinator.permits('following',t_fol,[r_fol]) is True


def test_distant_unclaimed_maneuver_reversal_does_not_hold_oneway_mainline_service():
    """An unclaimed multi-phase maneuver 4 km ahead must NOT block a one-way mainline service train at dispatch."""
    from expanded_coordination import ExpandedCoordinator
    p=Protection({'main':6000,'rev_out':1000},{},length=100)
    e=Engine(p,0,rolling_parts=set(p.lengths))
    e.rolling=ExpandedRolling(e,set(p.lengths),{'maneuvering','following'})
    e.coordinator=ExpandedCoordinator(
        e,{'maneuvering','following'},
        directions={'main':{1},'rev_out':{-1}},
        traffic_directions={'main':{1},'rev_out':{-1}},
    )
    p.park('maneuvering','main',4800);e.positions['maneuvering']=('main',4800)
    p.park('following','main',400);e.positions['following']=('main',400)
    phases=[
        dict(segments=[seg('main',4800,5800)]),
        dict(segments=[seg('main',5800,5600),seg('rev_out',0,600)]),
    ]
    e.coordinator.begin('maneuvering',phases)
    r_fol=Route([seg('main',400,5400)],p,'following')
    t_fol=Task('service:f:0',[[dict(segments=r_fol.segments)]],0)
    assert e.coordinator.permits('following',t_fol,[r_fol]) is True


def test_long_express_exit_claim_is_capped_to_local_throat():
    """A 6 km express pull-out prefix must cap its exit_claim to <=600m so it clears the yard throat quickly."""
    from expanded_coordination import ExpandedCoordinator
    p=Protection({'yard':400,'exp':6000,'turn':400},{},length=100)
    e=Engine(p,0,rolling_parts=set(p.lengths))
    e.rolling=ExpandedRolling(e,set(p.lengths),{'v1'})
    e.coordinator=ExpandedCoordinator(
        e,{'v1'},
        platforms={},
        directions={'yard':{-1,1},'exp':{1},'turn':{-1,1}},
        traffic_directions={'yard':{-1,1},'exp':{1},'turn':{-1,1}},
    )
    p.park('v1','yard',200);e.positions['v1']=('yard',200)
    r=Route([seg('yard',200,400),seg('exp',0,6000),seg('turn',0,300)],p,'v1')
    t=Task('expanded_empty:v1',[[dict(segments=r.segments)]],0)
    assert e.coordinator.permits('v1',t,[r]) is True
    assert 'v1' in e.coordinator.exit_claims
    assert e.coordinator.exit_claims['v1'][1].distance<=1000.0


def test_distant_reversal_span_destination_does_not_hold_following_mainline_train():
    """A train ending in a reversal_span 5 km ahead must NOT hold a following one-way mainline train at dispatch."""
    from expanded_coordination import ExpandedCoordinator
    p=Protection({'main':6000},{},length=100)
    e=Engine(p,0,rolling_parts=set(p.lengths))
    e.rolling=ExpandedRolling(e,set(p.lengths),{'lead','follow'})
    e.coordinator=ExpandedCoordinator(
        e,{'lead','follow'},
        directions={'main':{1}},
        traffic_directions={'main':{1}},
        reversal_spans={'main':[(5600,5900)]},
    )
    p.park('lead','main',3200);e.positions['lead']=('main',3200)
    p.park('follow','main',400);e.positions['follow']=('main',400)
    r_lead=Route([seg('main',400,5800)],p,'lead')
    t_lead=Task('service:l:0',[[dict(segments=r_lead.segments)]],0)
    e.rolling.states['lead']=dict(task=t_lead,age=0,route=r_lead,x=2800.0,speed=10.0,fraction=1.0,halted=False,expanded=True)
    r_fol=Route([seg('main',400,5800)],p,'follow')
    t_fol=Task('service:f:0',[[dict(segments=r_fol.segments)]],0)
    assert e.coordinator.permits('follow',t_fol,[r_fol]) is True


def test_lead_train_reversing_at_terminal_does_not_yield_to_following_train_behind_it():
    """A lead train entering a terminal reversal must NOT yield to a same-direction train physically behind it."""
    from expanded_coordination import ExpandedCoordinator
    p=Protection({'main':6000,'rev_out':1000},{},length=100)
    e=Engine(p,0,rolling_parts=set(p.lengths))
    e.rolling=ExpandedRolling(e,set(p.lengths),{'lead','behind'})
    e.coordinator=ExpandedCoordinator(
        e,{'lead','behind'},
        directions={'main':{1},'rev_out':{-1}},
        traffic_directions={'main':{1},'rev_out':{-1}},
    )
    p.park('lead','main',5400);e.positions['lead']=('main',5400)
    p.park('behind','main',3000);e.positions['behind']=('main',3000)
    r_behind=Route([seg('main',2000,5800)],p,'behind')
    t_behind=Task('service:b:0',[[dict(segments=r_behind.segments)]],0)
    e.rolling.states['behind']=dict(task=t_behind,age=0,route=r_behind,x=1000.0,speed=10.0,fraction=1.0,halted=False,expanded=True)
    r_app=Route([seg('main',5400,5800)],p,'lead')
    r_rev=Route([seg('main',5800,5600),seg('rev_out',0,600)],p,'lead')
    e.coordinator.begin('lead',[dict(segments=r_app.segments),dict(segments=r_rev.segments)])
    t_lead=Task('expanded_empty:lead',[[dict(segments=r_app.segments)]],0)
    assert e.coordinator.grant('lead',t_lead,r_app) is True


def test_parked_train_blocking_approaching_train_is_not_held_by_opposing_local_exit():
    """A train physically blocking an approaching train must NOT be denied exit on opposing_local_exit."""
    from expanded_coordination import ExpandedCoordinator
    p=Protection({'term':800,'out':800},{},length=100)
    e=Engine(p,0,rolling_parts=set(p.lengths))
    e.rolling=ExpandedRolling(e,set(p.lengths),{'parked','approaching'})
    e.coordinator=ExpandedCoordinator(
        e,{'parked','approaching'},
        directions={'term':{-1,1},'out':{-1,1}},
        traffic_directions={'term':{-1,1},'out':{-1,1}},
    )
    p.park('parked','term',650);e.positions['parked']=('term',650)
    p.park('approaching','term',250);e.positions['approaching']=('term',250)
    r_app=Route([seg('term',250,650)],p,'approaching')
    t_app=Task('expanded_empty:approaching',[[dict(segments=r_app.segments)]],0)
    e.rolling.states['approaching']=dict(task=t_app,age=0,route=r_app,x=0.0,speed=0.0,fraction=1.0,halted=True,expanded=True)
    e.coordinator.exit_claims['approaching']=(t_app,r_app)
    r_exit=Route([seg('term',650,200),seg('out',0,400)],p,'parked')
    t_exit=Task('expanded_empty:parked',[[dict(segments=r_exit.segments)]],0)
    assert e.coordinator.permits('parked',t_exit,[r_exit]) is True


def test_approaching_train_does_not_grab_exit_cell_before_blocked_merge_switch():
    """A train stopping before a blocked merge switch must not grab the exit track's first cell via margin padding."""
    from expanded_rolling import junction_windows
    p=Protection(
        {'app':500,'relay':300,'exit':500},
        {'sw1':dict(parts=['app','relay','exit'],mainline_intervals_m={'app':(500,500),'relay':(300,300),'exit':(0,0)})},
        length=100,margin=20,
    )
    r=Route([seg('app',100,500),seg('exit',0,400)],p,'t1')
    sw_enter=r.spans[('switch','sw1')][0]
    exit_cell_enter=r.spans[('cell','exit',0)][0]
    assert exit_cell_enter<sw_enter
    j_enter,_=junction_windows(r,0.,r.distance)[0]
    assert j_enter<=exit_cell_enter+1e-6


def test_stale_last_denial_on_moving_train_does_not_trigger_parked_exit_priority():
    """A moving train whose last_denial is stale must not hold yard pull-outs on parked_exit_priority."""
    from expanded_coordination import ExpandedCoordinator
    p=Protection({'yard':400,'main':3000},{},length=100)
    e=Engine(p,1000.0,rolling_parts=set(p.lengths))
    e.rolling=ExpandedRolling(e,set(p.lengths),{'pullout','moving'})
    e.coordinator=ExpandedCoordinator(
        e,{'pullout','moving'},
        directions={'yard':{-1,1},'main':{1}},
        traffic_directions={'yard':{-1,1},'main':{1}},
    )
    p.park('pullout','yard',200);e.positions['pullout']=('yard',200)
    p.park('moving','main',600);e.positions['moving']=('main',600)
    r_mov=Route([seg('main',200,2800)],p,'moving')
    t_mov=Task('expanded_empty:moving',[[dict(segments=r_mov.segments)]],0)
    e.rolling.states['moving']=dict(task=t_mov,age=0,route=r_mov,x=400.0,speed=15.0,fraction=1.0,halted=False,expanded=True)
    # Stale denial from 600s ago
    e.coordinator.last_denial['moving']=dict(vehicle_id='moving',label='old',reason='opposing_approach',other='other',first_s=300.0,last_s=400.0)
    r_pull=Route([seg('yard',200,400),seg('main',0,2000)],p,'pullout')
    t_pull=Task('expanded_empty:pullout',[[dict(segments=r_pull.segments)]],0)
    assert e.coordinator.grant('pullout',t_pull,r_pull) is True


def test_crossing_waiter_is_not_dropped_when_blocker_starts_departing_from_platform():
    """A crossing waiter must keep priority during the x=0, speed=0 tick when its blocker starts departing."""
    from expanded_coordination import ExpandedCoordinator
    p=Protection({'loc':1000,'exp':3000,'tail':400},{},length=100)
    e=Engine(p,100.0,rolling_parts=set(p.lengths))
    e.rolling=ExpandedRolling(e,set(p.lengths),{'waiter','blocker','next_exp'})
    e.coordinator=ExpandedCoordinator(
        e,{'waiter','blocker','next_exp'},
        directions={'loc':{1},'exp':{1},'tail':{-1,1}},
        traffic_directions={'loc':{1},'exp':{1},'tail':{-1,1}},
    )
    p.park('waiter','loc',500);e.positions['waiter']=('loc',500)
    p.park('blocker','exp',1500);e.positions['blocker']=('exp',1500)
    p.park('next_exp','exp',400);e.positions['next_exp']=('exp',400)
    # Blocker just started departing (x=0, speed=0, not halted, not denied)
    r_blk=Route([seg('exp',1500,2600)],p,'blocker')
    t_blk=Task('service:b:0',[[dict(segments=r_blk.segments)]],100.0)
    e.rolling.states['blocker']=dict(task=t_blk,age=0,route=r_blk,x=0.0,speed=0.0,fraction=1.0,halted=False,expanded=True)
    # Waiter wants to cross exp at 1500 -> tail
    r_w0=Route([seg('loc',500,600),seg('exp',1450,1550)],p,'waiter')
    r_w1=Route([seg('exp',1550,1450),seg('tail',0,300)],p,'waiter')
    e.coordinator.begin('waiter',[dict(segments=r_w0.segments),dict(segments=r_w1.segments)])
    t_w=Task('expanded_empty:waiter',[[dict(segments=r_w0.segments)]],100.0)
    e.pending['waiter']=(t_w,0);e.pending_routes['waiter']=[[r_w0]]
    assert e.coordinator.grant('waiter',t_w,r_w0) is False
    assert 'waiter' in e.coordinator.crossing_waiters
    # Next express train must yield to waiter instead of dropping waiter from crossing_waiters
    r_nxt=Route([seg('exp',400,2200)],p,'next_exp')
    t_nxt=Task('service:n:0',[[dict(segments=r_nxt.segments)]],100.0)
    assert e.coordinator.permits('next_exp',t_nxt,[r_nxt]) is False
    assert e.coordinator.last_denial['next_exp']['reason']=='yielding_to_crossing_waiter'


def test_interlocking_waiter_enqueues_for_target_while_blocked_by_transient_crossing_train():
    """A train at the interlocking waiting on a transient crossing train must enter admission_queue for its target berth."""
    from expanded_coordination import ExpandedCoordinator
    p=Protection({'loc':1000,'exp':3000,'dest':1000},{},length=100)
    e=Engine(p,100.0,rolling_parts=set(p.lengths))
    e.rolling=ExpandedRolling(e,set(p.lengths),{'waiter','crossing'})
    e.coordinator=ExpandedCoordinator(
        e,{'waiter','crossing'},
        directions={'loc':{1},'exp':{1},'dest':{-1,1}},
        traffic_directions={'loc':{1},'exp':{1},'dest':{-1,1}},
    )
    p.park('waiter','loc',500);e.positions['waiter']=('loc',500)
    p.park('crossing','exp',1500);e.positions['crossing']=('exp',1500)
    r_cr=Route([seg('exp',1500,2600)],p,'crossing')
    t_cr=Task('service:c:0',[[dict(segments=r_cr.segments)]],100.0)
    e.rolling.states['crossing']=dict(task=t_cr,age=0,route=r_cr,x=10.0,speed=10.0,fraction=1.0,halted=False,expanded=True)
    r_w0=Route([seg('loc',500,600),seg('exp',1450,1550)],p,'waiter')
    r_w1=Route([seg('exp',1550,1450),seg('dest',0,300)],p,'waiter')
    e.coordinator.begin('waiter',[dict(segments=r_w0.segments),dict(segments=r_w1.segments)])
    t_w=Task('expanded_empty:waiter',[[dict(segments=r_w0.segments)]],100.0)
    e.pending['waiter']=(t_w,0);e.pending_routes['waiter']=[[r_w0]]
    assert e.coordinator.grant('waiter',t_w,r_w0) is False
    assert 'waiter' in e.coordinator.admission_queue
    assert 'waiter' in e.coordinator.crossing_waiters


def test_twoway_segment_after_capped_long_express_prefix_gets_direction_protection():
    """Capping a long express prefix in scope() must leave intervening two-way segments protected by DirectionProtection."""
    from expanded_coordination import ExpandedCoordinator
    p=Protection({'yard':400,'exp':5000,'twoway':1500,'term':600},{},length=100)
    e=Engine(p,0,rolling_parts=set(p.lengths))
    e.rolling=ExpandedRolling(e,set(p.lengths),{'v1'})
    e.coordinator=ExpandedCoordinator(
        e,{'v1'},
        platforms={'term':[300.0]},
        directions={'yard':{-1,1},'exp':{1},'twoway':{-1,1},'term':{1}},
        traffic_directions={'yard':{-1,1},'exp':{1},'twoway':{-1,1},'term':{1}},
    )
    p.park('v1','yard',200);e.positions['v1']=('yard',200)
    r=Route([seg('yard',200,400),seg('exp',0,5000),seg('twoway',0,1500),seg('term',0,500)],p,'v1')
    t=Task('expanded_empty:v1',[[dict(segments=r.segments)]],0)
    boundary,_,prefix=e.coordinator.scope(r,t)
    assert prefix.distance<=1000.0
    assert boundary>prefix.distance
    secs=e.coordinator.direction_protection.sections(r,t)
    assert any(s['twoway'] and s['start']>=prefix.distance-1e-6 for s in secs)


def test_yard_lead_train_blocking_approaching_train_is_not_held_by_opposing_direction_occupied():
    """A train physically blocking another train on a yard lead must not be held by opposing_direction_occupied."""
    from expanded_coordination import ExpandedCoordinator
    p=Protection({'siding':400,'lead':600,'twoway':1500,'main':1000},{},length=100)
    e=Engine(p,0,rolling_parts=set(p.lengths))
    e.rolling=ExpandedRolling(e,set(p.lengths),{'lead_v','behind_v'})
    e.coordinator=ExpandedCoordinator(
        e,{'lead_v','behind_v'},
        platforms={'main':[400.0]},
        directions={'siding':{-1,1},'lead':{-1,1},'twoway':{-1,1},'main':{1}},
        traffic_directions={'siding':{-1,1},'lead':{-1,1},'twoway':{-1,1},'main':{1}},
    )
    p.park('lead_v','lead',300);e.positions['lead_v']=('lead',300)
    p.park('behind_v','siding',200);e.positions['behind_v']=('siding',200)
    # behind_v is trying to cross lead (where lead_v is parked) -> physically blocked by lead_v
    r_beh=Route([seg('siding',200,400),seg('lead',600,100)],p,'behind_v')
    t_beh=Task('expanded_empty:behind_v',[[dict(segments=r_beh.segments)]],0)
    e.rolling.states['behind_v']=dict(task=t_beh,age=0,route=r_beh,x=50.0,speed=0.0,fraction=1.0,halted=False,expanded=True)
    # lead_v is leaving lead -> twoway -> main
    r_lead=Route([seg('lead',300,600),seg('twoway',0,1500),seg('main',0,900)],p,'lead_v')
    t_lead=Task('expanded_empty:lead_v',[[dict(segments=r_lead.segments)]],0)
    lim=e.coordinator.direction_protection.limit('lead_v',t_lead,r_lead,0.0,400.0)
    assert lim>0.0


def test_direction_protection_does_not_claim_section_in_front_of_oncoming_moving_mainline_train():
    """DirectionProtection.limit() must not grant a wrong-rail section while an oncoming mainline train is already moving toward it."""
    from expanded_coordination import ExpandedCoordinator
    p=Protection({'yard':400,'main':3000,'term':600},{},length=100)
    e=Engine(p,0,rolling_parts=set(p.lengths))
    e.rolling=ExpandedRolling(e,set(p.lengths),{'empty_v','main_v'})
    e.coordinator=ExpandedCoordinator(
        e,{'empty_v','main_v'},
        platforms={'main':[300.0,2700.0]},
        directions={'yard':{-1,1},'main':{-1},'term':{-1,1}},
        traffic_directions={'yard':{-1,1},'main':{-1},'term':{-1,1}},
    )
    # main_v is already moving -1 along main (2600 -> 400), currently at x=200 (pos=2400), not yet touching [500,1500]
    p.park('main_v','main',2400);e.positions['main_v']=('main',2400)
    r_main=Route([seg('main',2600,400)],p,'main_v')
    t_main=Task('service:2:0',[[dict(segments=r_main.segments)]],0)
    e.rolling.states['main_v']=dict(task=t_main,age=0,route=r_main,x=200.0,speed=20.0,fraction=1.0,halted=False,expanded=True)
    # empty_v tries to enter main going +1 (wrong-rail) from yard
    p.park('empty_v','yard',200);e.positions['empty_v']=('yard',200)
    r_emp=Route([seg('yard',200,400),seg('main',0,2800),seg('term',0,500)],p,'empty_v')
    t_emp=Task('expanded_empty:empty_v',[[dict(segments=r_emp.segments)]],0)
    e.coordinator.direction_protection.limit('empty_v',t_emp,r_emp,0.0,600.0)
    assert not e.coordinator.direction_protection.claims


def test_branch_train_does_not_claim_reversal_in_front_of_oncoming_mainline_train_via_ahead_of_claim():
    """A train on a side branch must not treat itself as ahead_of_claim of a 20 m/s train already on the mainline."""
    from expanded_coordination import ExpandedCoordinator
    p=Protection({'branch':2000,'main':2000,'pocket':400},{},length=100)
    e=Engine(p,0,rolling_parts=set(p.lengths))
    e.rolling=ExpandedRolling(e,set(p.lengths),{'branch_v','main_v'})
    e.coordinator=ExpandedCoordinator(
        e,{'branch_v','main_v'},
        directions={'branch':{-1},'main':{-1},'pocket':{-1,1}},
        traffic_directions={'branch':{-1},'main':{-1},'pocket':{-1,1}},
    )
    # main_v is already moving -1 along main (1300 -> 400), currently at pos=900
    p.park('main_v','main',900);e.positions['main_v']=('main',900)
    r_main=Route([seg('main',1300,400)],p,'main_v')
    t_main=Task('service:2:0',[[dict(segments=r_main.segments)]],0)
    e.rolling.states['main_v']=dict(task=t_main,age=0,route=r_main,x=400.0,speed=20.0,fraction=1.0,halted=False,expanded=True)
    # branch_v is still on branch (pos=1500), planning to merge onto main at 660->590->pocket, then reverse +1 onto main 590->620
    p.park('branch_v','branch',1500);e.positions['branch_v']=('branch',1500)
    r_b0=Route([seg('branch',1500,0),seg('main',660,590),seg('pocket',200,100)],p,'branch_v')
    r_b1=Route([seg('pocket',100,200),seg('main',590,620)],p,'branch_v')
    e.coordinator.begin('branch_v',[dict(segments=r_b0.segments),dict(segments=r_b1.segments)])
    t_b=Task('expanded_empty:branch_v',[[dict(segments=r_b0.segments)]],0)
    assert e.coordinator.grant('branch_v',t_b,r_b0) is False


def test_physically_blocks_is_false_for_moving_train_with_recent_last_denial():
    """A train currently moving at 20 m/s is never physically blocked, even if it has a recent last_denial."""
    from expanded_coordination import ExpandedCoordinator
    p=Protection({'main':2000},{},length=100)
    e=Engine(p,100.0,rolling_parts=set(p.lengths))
    e.rolling=ExpandedRolling(e,set(p.lengths),{'v1','v2'})
    e.coordinator=ExpandedCoordinator(e,{'v1','v2'},directions={'main':{-1}},traffic_directions={'main':{-1}})
    r=Route([seg('main',1500,300)],p,'v2')
    t=Task('service:2:0',[[dict(segments=r.segments)]],0)
    e.rolling.states['v2']=dict(task=t,age=0,route=r,x=400.0,speed=20.0,fraction=1.0,halted=False,expanded=True)
    e.coordinator.last_denial['v2']=dict(vehicle_id='v2',label='old',reason='opposing_approach',other='v1',first_s=80.0,last_s=95.0)
    assert e.coordinator._physically_blocks('v1','v2') is False


def test_earlier_merge_request_does_not_hold_ready_train_while_earlier_waiter_is_blocked_on_crossing():
    """A ready yard pull-out must not be held on earlier_merge_request if the earlier waiter is blocked on an intermediate crossing."""
    from expanded_coordination import ExpandedCoordinator
    p=Protection({'loc':1000,'exp':3000,'yard':400,'dest':1000},{},length=100)
    e=Engine(p,100.0,rolling_parts=set(p.lengths))
    e.rolling=ExpandedRolling(e,set(p.lengths),{'waiter','crossing','pullout'})
    e.coordinator=ExpandedCoordinator(
        e,{'waiter','crossing','pullout'},
        directions={'loc':{1},'exp':{1},'yard':{-1,1},'dest':{-1,1}},
        traffic_directions={'loc':{1},'exp':{1},'yard':{-1,1},'dest':{-1,1}},
    )
    p.park('waiter','loc',500);e.positions['waiter']=('loc',500)
    p.park('crossing','exp',1500);e.positions['crossing']=('exp',1500)
    p.park('pullout','yard',200);e.positions['pullout']=('yard',200)
    r_cr=Route([seg('exp',1500,2600)],p,'crossing')
    t_cr=Task('service:c:0',[[dict(segments=r_cr.segments)]],100.0)
    e.rolling.states['crossing']=dict(task=t_cr,age=0,route=r_cr,x=10.0,speed=10.0,fraction=1.0,halted=False,expanded=True)
    r_w0=Route([seg('loc',500,600),seg('exp',1450,1550)],p,'waiter')
    r_w1=Route([seg('exp',1550,1450),seg('dest',0,300)],p,'waiter')
    e.coordinator.begin('waiter',[dict(segments=r_w0.segments),dict(segments=r_w1.segments)])
    t_w=Task('expanded_empty:waiter',[[dict(segments=r_w0.segments)]],100.0)
    e.pending['waiter']=(t_w,0);e.pending_routes['waiter']=[[r_w0]]
    assert e.coordinator.grant('waiter',t_w,r_w0) is False
    # pullout goes straight yard -> dest (does not touch exp) and must be granted immediately
    r_p=Route([seg('yard',200,400),seg('dest',0,300)],p,'pullout')
    t_p=Task('expanded_empty:pullout',[[dict(segments=r_p.segments)]],100.0)
    assert e.coordinator.grant('pullout',t_p,r_p) is True


def test_direction_protection_limit_ignores_already_entered_tail_cells_behind_x():
    """DirectionProtection.limit() must not return a negative limit from tail cells with enter < x."""
    from expanded_coordination import ExpandedCoordinator
    p=Protection({'twoway':2000},{},length=100,margin=20)
    e=Engine(p,0,rolling_parts=set(p.lengths))
    e.rolling=ExpandedRolling(e,set(p.lengths),{'v1','v2'})
    e.coordinator=ExpandedCoordinator(e,{'v1','v2'},directions={'twoway':{-1,1}},traffic_directions={'twoway':{-1,1}})
    r1=Route([seg('twoway',500,1200)],p,'v1')
    t1=Task('service:J:4',[[dict(segments=r1.segments)]],0)
    # Opposing direction claim covering the whole two-way part
    r2=Route([seg('twoway',1800,200)],p,'v2')
    t2=Task('expanded_empty:v2',[[dict(segments=r2.segments)]],0)
    e.coordinator.direction_protection.claims.append(dict(
        vehicle='v2',task=t2,entered=False,
        section=dict(start=0.0,end=r2.distance,resources=r2.resources,hold_resources=r2.resources,
                     pieces=[('twoway',200,1800,-1)],twoway=True),
    ))
    lim=e.coordinator.direction_protection.limit('v1',t1,r1,0.15,50.0)
    assert lim>=0.0


def test_local_exit_clearance_promised_does_not_hold_transitive_physical_blocker():
    """Do not hold a service train on local_exit_clearance_promised when it transitively blocks the exit-claim holder."""
    from expanded_coordination import ExpandedCoordinator
    p=Protection({'mid':2000,'main':2000},{},length=100,margin=20)
    e=Engine(p,0,rolling_parts=set(p.lengths))
    e.rolling=ExpandedRolling(e,set(p.lengths),{'svc','lead_emp','trail_emp'})
    e.coordinator=ExpandedCoordinator(e,{'svc','lead_emp','trail_emp'},
                                      directions={'mid':{-1,1},'main':{1}},
                                      traffic_directions={'mid':{-1,1},'main':{1}})
    # svc parked on main@600; lead_emp stopped on mid@450 merging onto main@580 (physically blocked by svc);
    # trail_emp stopped on mid@320 (physically blocked by lead_emp) with exit_claim covering main@900 (svc's target)
    p.park('svc','main',600);e.positions['svc']=('main',600)
    p.park('lead_emp','mid',450);e.positions['lead_emp']=('mid',450)
    p.park('trail_emp','mid',300);e.positions['trail_emp']=('mid',300)
    r_lead=Route([seg('mid',450,480),seg('main',580,1000)],p,'lead_emp')
    t_lead=Task('expanded_empty:lead',[[dict(segments=r_lead.segments)]],0)
    e.rolling.states['lead_emp']=dict(task=t_lead,age=0,route=r_lead,x=0.0,speed=0.0,fraction=0.0,halted=True,expanded=True)
    r_trail=Route([seg('mid',300,480),seg('main',580,1200)],p,'trail_emp')
    t_trail=Task('expanded_empty:trail',[[dict(segments=r_trail.segments)]],0)
    e.rolling.states['trail_emp']=dict(task=t_trail,age=0,route=r_trail,x=0.0,speed=0.0,fraction=0.0,halted=True,expanded=True)
    e.coordinator.exit_claims['trail_emp']=(t_trail,r_trail)
    r_svc=Route([seg('main',600,900)],p,'svc')
    t_svc=Task('service:F:11',[[dict(segments=r_svc.segments)]],0)
    assert e.coordinator._physically_blocks('svc','trail_emp') is True
    assert e.coordinator.permits('svc',t_svc,[r_svc]) is True


def test_destination_promised_does_not_hold_transitive_physical_blocker():
    """Do not hold a train on destination_promised when it transitively blocks the claim holder."""
    from expanded_coordination import ExpandedCoordinator
    p=Protection({'branch':2000,'main':2000},{},length=100,margin=20)
    e=Engine(p,0,rolling_parts=set(p.lengths))
    e.rolling=ExpandedRolling(e,set(p.lengths),{'v0','v1','v2'})
    e.coordinator=ExpandedCoordinator(e,{'v0','v1','v2'},
                                      directions={'branch':{1},'main':{1}},
                                      traffic_directions={'branch':{1},'main':{1}})
    # v0 parked on main@600; v1 pending on branch@500 denied on destination_occupied(v0);
    # v2 stopped on branch@350 behind v1 with a one-way rolling route ending at main@900 (v0's target).
    p.park('v0','main',600);e.positions['v0']=('main',600)
    p.park('v1','branch',500);e.positions['v1']=('branch',500)
    p.park('v2','branch',350);e.positions['v2']=('branch',350)
    e.coordinator.last_denial['v1']=dict(vehicle_id='v1',label='service:5:14',reason='destination_occupied',other='v0',first_s=0.0,last_s=0.0)
    r2=Route([seg('branch',350,600),seg('main',600,900)],p,'v2')
    t2=Task('service:4:13',[[dict(segments=r2.segments)]],0)
    e.rolling.states['v2']=dict(task=t2,age=0,route=r2,x=0.0,speed=0.0,fraction=0.0,halted=True,expanded=True)
    r0=Route([seg('main',600,900)],p,'v0')
    t0=Task('service:2:29',[[dict(segments=r0.segments)]],0)
    assert e.coordinator._physically_blocks('v0','v2') is True
    assert e.coordinator.grant('v0',t0,r0) is True


def test_yard_pullout_crossing_waiter_survives_late_service_blocker_and_holds_relay_entry():
    """A yard pull-out waiting on a late-but-unblocked service train at its target must hold competing relay entries."""
    from expanded_coordination import ExpandedCoordinator
    p=Protection({'yard':400,'relay':1000,'nb':1000,'dest':1000},{},length=100)
    e=Engine(p,100.0,rolling_parts=set(p.lengths))
    e.rolling=ExpandedRolling(e,set(p.lengths),{'pullout','prev','arriving'})
    e.coordinator=ExpandedCoordinator(
        e,{'pullout','prev','arriving'},
        directions={'yard':{-1,1},'relay':{-1,1},'nb':{1},'dest':{-1}},
        traffic_directions={'yard':{-1,1},'relay':{-1,1},'nb':{1},'dest':{-1}},
    )
    p.park('pullout','yard',200);e.positions['pullout']=('yard',200)
    p.park('prev','dest',500);e.positions['prev']=('dest',500)
    p.park('arriving','nb',200);e.positions['arriving']=('nb',200)
    # prev is a late service train on dest (earliest < now), not denied
    r_prev=Route([seg('dest',500,100)],p,'prev')
    t_prev=Task('service:R:0',[[dict(segments=r_prev.segments)]],50.0)
    e.pending['prev']=(t_prev,0);e.pending_routes['prev']=[[r_prev]]
    # pullout wants yard -> relay -> dest
    r_po=Route([seg('yard',200,400),seg('relay',880,360),seg('dest',700,500)],p,'pullout')
    t_po=Task('expanded_empty:pullout',[[dict(segments=r_po.segments)]],80.0)
    e.pending['pullout']=(t_po,0);e.pending_routes['pullout']=[[r_po]]
    assert e.coordinator.grant('pullout',t_po,r_po) is False
    assert 'pullout' in e.coordinator.crossing_waiters
    # Advance clock: arriving shows up later (105.0 > 100.0) and must yield to pullout
    e.now=105.0
    r_arr=Route([seg('nb',200,400),seg('relay',360,450)],p,'arriving')
    t_arr=Task('expanded_empty:arriving',[[dict(segments=r_arr.segments)]],105.0)
    e.pending['arriving']=(t_arr,0);e.pending_routes['arriving']=[[r_arr]]
    assert e.coordinator.grant('arriving',t_arr,r_arr) is False
    assert e.coordinator.last_denial['arriving']['reason']=='yielding_to_crossing_waiter'
    assert e.coordinator.last_denial['arriving']['other']=='pullout'
    # If arriving had been waiting LONGER than pullout (FIFO: 90.0 < 100.0), arriving must NOT yield
    e.coordinator.wait_since['arriving']=(t_arr,90.0)
    assert e.coordinator.grant('arriving',t_arr,r_arr) is True
    # Reset arriving as newer and verify: if prev itself becomes denied/stalled, crossing_waiter deactivates
    e.coordinator.claims.pop('arriving',None)
    e.coordinator.wait_since['arriving']=(t_arr,105.0)
    e.coordinator.last_denial['prev']=dict(vehicle_id='prev',label='service:R:0',reason='destination_occupied',other='x',first_s=105.0,last_s=105.0)
    assert e.coordinator.grant('arriving',t_arr,r_arr) is True


def test_service_arrival_decouples_stale_yard_layup_when_slot_held_long_term():
    """A revenue arrival pre-coupled with a missed layup decouples if the yard slot is held >5 min, but waits if leaving soon."""
    from expanded_coordination import ExpandedCoordinator
    p=Protection({'main':1000,'yard':400},{},length=100)
    e=Engine(p,1000.0,rolling_parts=set(p.lengths))
    e.rolling=ExpandedRolling(e,set(p.lengths),{'arr','parked'})
    e.coordinator=ExpandedCoordinator(
        e,{'arr','parked'},
        directions={'main':{1},'yard':{-1,1}},
        traffic_directions={'main':{1},'yard':{-1,1}},
    )
    p.park('arr','main',200);e.positions['arr']=('main',200)
    p.park('parked','yard',200);e.positions['parked']=('yard',200)
    r_svc=Route([seg('main',200,800)],p,'arr')
    r_yard=Route([seg('main',800,1000),seg('yard',0,200)],p,'arr')
    t_svc=Task('service:2:50',[[dict(segments=r_svc.segments)]],1000.0)
    # Case 1: parked train leaving soon (60s) -> must NOT decouple
    r_exit=Route([seg('yard',200,60)],p,'parked')
    e.pending['parked']=(Task('expanded_empty:exit',[[dict(segments=r_exit.segments)]],1060.0),0)
    e.coordinator.begin('arr',[dict(segments=r_svc.segments),dict(segments=r_yard.segments)])
    assert e.coordinator.grant('arr',t_svc,r_svc) is False
    assert 'arr' in e.coordinator.maneuvers
    # Case 2: parked train sitting for 4 hours (>300s) -> decouples stale yard layup and grants terminal arrival
    e.pending['parked']=(Task('expanded_empty:exit',[[dict(segments=r_exit.segments)]],15000.0),0)
    assert e.coordinator.grant('arr',t_svc,r_svc) is True
    assert 'arr' not in e.coordinator.maneuvers


def test_opposing_moving_train_protects_braking_envelope_of_claimed_empty_train():
    """opposing_moving_train must still protect a moving empty train's braking envelope even after its tail is in claims."""
    from expanded_coordination import ExpandedCoordinator, directed_pieces
    p=Protection({'main':2000,'yard':400},{},length=100)
    e=Engine(p,100.0,rolling_parts=set(p.lengths))
    e.rolling=ExpandedRolling(e,set(p.lengths),{'mover','opposer'})
    e.coordinator=ExpandedCoordinator(
        e,{'mover','opposer'},
        directions={'main':{-1,1},'yard':{-1,1}},
        traffic_directions={'main':{-1,1},'yard':{-1,1}},
    )
    p.park('mover','main',1200);e.positions['mover']=('main',1200)
    p.park('opposer','main',400);e.positions['opposer']=('main',400)
    r_m=Route([seg('main',1500,0),seg('yard',0,200)],p,'mover')
    r_tail=Route([seg('main',200,0),seg('yard',0,200)],p,'mover')
    t_m=Task('expanded_empty:m',[[dict(segments=r_m.segments)]],0.0)
    # mover is at x=300 (main @ 1200m), moving at 20 m/s toward 0; its tail [200..0]+yard is already in claims
    e.rolling.states['mover']=dict(task=t_m,age=0,route=r_m,x=300.0,speed=20.0,fraction=1.0,halted=False,expanded=True)
    e.coordinator.claims['mover']=(t_m,[r_tail],r_tail)
    # opposer wants to reserve main 900 -> 1150 (inside mover's braking envelope, before mover's tail)
    r_opp=Route([seg('main',900,1150)],p,'opposer')
    assert e.coordinator.opposing_moving_train('opposer',directed_pieces([r_opp]),route_res=r_opp.resources)=='mover'
    # Once mover is stopped (speed=0), opposing_moving_train does not block opposer
    e.rolling.states['mover']['speed']=0.0
    assert e.coordinator.opposing_moving_train('opposer',directed_pieces([r_opp]),route_res=r_opp.resources) is None


def test_direction_protection_drops_unentered_opposing_claim_inside_committed_braking_distance():
    """An unentered opposing direction claim inside a 20 m/s train's braking distance is dropped instead of causing negative slack."""
    from expanded_coordination import ExpandedCoordinator, directed_pieces
    p=Protection({'main':2000},{},length=100)
    e=Engine(p,100.0,rolling_parts=set(p.lengths))
    e.rolling=ExpandedRolling(e,set(p.lengths),{'mover','opposer'})
    e.coordinator=ExpandedCoordinator(
        e,{'mover','opposer'},
        directions={'main':{-1,1}},
        traffic_directions={'main':{-1,1}},
    )
    p.park('mover','main',1200);e.positions['mover']=('main',1200)
    p.park('opposer','main',200);e.positions['opposer']=('main',200)
    r_m=Route([seg('main',1500,100)],p,'mover')
    t_m=Task('expanded_empty:m',[[dict(segments=r_m.segments)]],0.0)
    e.rolling.states['mover']=dict(task=t_m,age=0,route=r_m,x=300.0,speed=20.0,fraction=1.0,halted=False,expanded=True)
    # opposer holds an unentered DirectionProtection claim on main 900 -> 1080 (only ~120m ahead of mover at 1200m, <182m braking dist)
    r_sec=Route([seg('main',900,1080)],p,'opposer')
    t_o=Task('expanded_empty:o',[[dict(segments=r_sec.segments)]],0.0)
    sec=dict(start=700.0,end=880.0,resources=r_sec.resources,hold_resources=r_sec.resources,pieces=directed_pieces([r_sec]),twoway=True)
    e.coordinator.direction_protection.claims.append(dict(vehicle='opposer',task=t_o,section=sec,entered=False))
    lim=e.coordinator.direction_protection.limit('mover',t_m,r_m,300.0,600.0)
    assert lim==r_m.distance
    assert e.coordinator.direction_protection.claims==[]


def test_opposing_moving_train_detects_launching_service_train_at_speed_zero():
    """A launching service train (speed=0, halted=False) must still block an opposing counterflow exit, while a halted train far away does not."""
    from expanded_coordination import ExpandedCoordinator, directed_pieces
    p=Protection({'main':2000},{},length=100)
    e=Engine(p,100.0,rolling_parts=set(p.lengths))
    e.rolling=ExpandedRolling(e,set(p.lengths),{'svc','empty'})
    e.coordinator=ExpandedCoordinator(
        e,{'svc','empty'},
        directions={'main':{1}},
        traffic_directions={'main':{1}},
    )
    p.park('svc','main',200);e.positions['svc']=('main',200)
    p.park('empty','main',1200);e.positions['empty']=('main',1200)
    r_svc=Route([seg('main',200,1400)],p,'svc')
    t_svc=Task('service:1:32',[[dict(segments=r_svc.segments)]],100.0)
    r_emp=Route([seg('main',1200,700)],p,'empty')
    # Launching service train (x=0, speed=0, halted=False) -> must block opposing empty exit
    e.rolling.states['svc']=dict(task=t_svc,age=0,route=r_svc,x=0.0,speed=0.0,fraction=1.0,halted=False,expanded=True)
    assert e.coordinator.opposing_moving_train('empty',directed_pieces([r_emp]),route_res=r_emp.resources)=='svc'
    # Halted service train (speed=0, halted=True) outside empty's route_res -> does not block
    e.rolling.states['svc']['halted']=True
    assert e.coordinator.opposing_moving_train('empty',directed_pieces([r_emp]),route_res=r_emp.resources) is None


def test_permits_holds_service_train_when_destination_occupant_must_reverse_opposing():
    """A one-way service train must not pull up behind a train on its destination platform whose pending empty move reverses opposing."""
    from expanded_coordination import ExpandedCoordinator
    p=Protection({'main':2000},{},length=100)
    e=Engine(p,100.0,rolling_parts=set(p.lengths))
    e.rolling=ExpandedRolling(e,set(p.lengths),{'svc','rev'})
    e.coordinator=ExpandedCoordinator(
        e,{'svc','rev'},
        directions={'main':{1}},
        traffic_directions={'main':{1}},
    )
    p.park('svc','main',200);e.positions['svc']=('main',200)
    p.park('rev','main',1200);e.positions['rev']=('main',1200)
    r_rev=Route([seg('main',1200,500)],p,'rev')
    t_rev=Task('expanded_empty:rev',[[dict(segments=r_rev.segments)]],100.0)
    e.pending['rev']=(t_rev,0);e.pending_routes['rev']=[[r_rev]]
    r_svc=Route([seg('main',200,1200)],p,'svc')
    t_svc=Task('service:1:32',[[dict(segments=r_svc.segments)]],100.0)
    # rev occupies svc's destination (1200) and reverses opposing -> svc must wait
    assert e.coordinator.permits('svc',t_svc,[r_svc]) is False
    assert e.coordinator.last_denial['svc']['reason']=='opposing_approach'
