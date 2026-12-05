import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from physical_core import Engine,Protection,Task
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
