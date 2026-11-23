from pathlib import Path
import sys,pytest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from physical_core import Engine,Protection,Task
from test_physical import segment

def following(step=1,stop=False,instant=False,reverse=False,gap=800):
    e=Engine(Protection({'track':5000},{},length=150,margin=25),0,
             rolling_parts={'track'},step_s=step)
    def lead():
        yield Task('lead',[[dict(segments=[segment(1000,3500,speed=20)])]],0)
    def follow():
        yield Task('follow',[[dict(segments=[segment(1000-gap,3500,speed=20)])]],0)
    records=[('A',lead(),1000),('B',follow(),1000-gap)]
    for v,p,x in records[::(-1 if reverse else 1)]:e.add(v,p,'track',x)
    if stop:e.event(35.3,0,'emergency_stop','A',{'instant':instant})
    e.run(180)
    return e

def test_following_starts_before_leader_reaches_next_station():
    e=following()
    assert next(m for m in e.moves if m['vehicle_id']=='B')['motion_start_s']<10
    assert e.position_at('B',60)[1]>200
    assert not e.audit()['occupancy_errors']

@pytest.mark.parametrize('step',[1,.5,.25])
@pytest.mark.parametrize('instant',[False,True])
def test_unexpected_stop_keeps_follower_clear(step,instant):
    e=following(step,True,instant)
    for i in range(3601):
        t=i*.05
        assert e.position_at('A',t)[1]-e.position_at('B',t)[1]>=175-1e-5
    assert not e.check_body_coverage(.25)['unprotected_body_samples']
    assert e.rolling.states['B']['speed']==pytest.approx(0,abs=1e-6)
    assert not e.audit()['occupancy_errors']

def test_vehicle_iteration_order_does_not_change_result():
    a=following();b=following(reverse=True)
    assert a.positions==b.positions

def test_parked_obstacle_is_not_ignored():
    e=Engine(Protection({'track':3000},{},length=150,margin=25),0,
             rolling_parts={'track'},step_s=1)
    def parked():
        if False:yield
    def follower():yield Task('move',[[dict(segments=[segment(200,2500,speed=20)])]],0)
    e.add('A',parked(),'track',1200);e.add('B',follower(),'track',200);e.run(200)
    assert 200<e.positions['B'][1]<=1025
    assert e.rolling.states['B']['speed']==pytest.approx(0,abs=1e-6)


@pytest.mark.parametrize('step',[1,.5,.25])
def test_close_following_survives_instant_stop(step):
    e=following(step,True,True,gap=250)
    for i in range(3601):
        t=i*.05
        assert e.position_at('A',t)[1]-e.position_at('B',t)[1]>=175-1e-5
    assert e.rolling.states['B']['speed']==pytest.approx(0,abs=1e-6)

def test_switch_movements_remain_exclusive():
    p=Protection({'a':3000,'b':3000},{'cross':{'parts':[],
        'mainline_intervals_m':{'a':[1400,1600],'b':[1400,1600]}}},length=20,margin=25)
    e=Engine(p,0,rolling_parts={'a'},step_s=1)
    def a():yield Task('straight',[[dict(segments=[segment(100,2500,'a',20)])]],0)
    def b():yield Task('cross',[[dict(segments=[segment(100,2500,'b',20)])]],30)
    e.add('A',a(),'a',100);e.add('B',b(),'b',100);e.run(300)
    assert e.completed=={'A','B'}
    assert not e.audit()['occupancy_errors']
    assert not e.check_body_coverage(.25)['unprotected_body_samples']

def test_finer_steps_give_similar_unobstructed_arrival_times():
    arrivals=[]
    for step in [1,.5,.25]:
        e=following(step)
        arrivals.append(next(m['end_s'] for m in e.moves if m['vehicle_id']=='A'))
    assert max(arrivals)-min(arrivals)<=1.01


def test_incoming_train_does_not_trap_a_terminal_departure():
    p=Protection({'a':1200,'b':1200,'link':50},{'terminal':{'parts':['link'],
        'mainline_intervals_m':{'a':[500,700],'b':[500,700]}}},length=20,margin=25)
    e=Engine(p,0,rolling_parts={'a','b'})
    def incoming():yield Task('in',[[dict(segments=[segment(100,900,'a',20)])]],0)
    def leaving():
        yield Task('out',[[dict(segments=[segment(900,600,'a',20),segment(0,50,'link',5),
                                         segment(600,100,'b',20)])]],120)
    e.add('incoming',incoming(),'a',100);e.add('leaving',leaving(),'a',900)
    e.run(400)
    assert e.completed=={'incoming','leaving'}
    assert not e.audit()['occupancy_errors']

def test_rolling_follower_waits_behind_an_atomic_departure():
    p=Protection({'a':3000},{'switch':{'parts':[],
        'mainline_intervals_m':{'a':[1400,1600]}}},length=150,margin=25)
    e=Engine(p,0,rolling_parts={'a'})
    def lead():yield Task('through_switch',[[dict(segments=[segment(1000,2500,'a',20)])]],30)
    def follow():yield Task('approach',[[dict(segments=[segment(200,1000,'a',20)])]],0)
    e.add('A',lead(),'a',1000);e.add('B',follow(),'a',200);e.run(250)
    assert e.completed=={'A','B'}
    assert e.position_at('B',20)[1]<825
    assert e.rolling.checks>0
    assert not e.check_body_coverage(.25)['unprotected_body_samples']


def test_three_train_queue_survives_front_train_stop():
    from validate_rolling import minimum_gap
    e=Engine(Protection({'track':5000},{},length=150,margin=25),0,rolling_parts={'track'})
    def program(x):yield Task('follow',[[dict(segments=[segment(x,3500,speed=20)])]],0)
    for v,x in [('A',1000),('B',750),('C',500)]:e.add(v,program(x),'track',x)
    e.event(35.3,0,'emergency_stop','A',{'instant':True});e.run(180)
    assert minimum_gap(e,'A','B',180)>=175-1e-5
    assert minimum_gap(e,'B','C',180)>=175-1e-5
    assert not e.audit()['occupancy_errors']

def test_opposing_trains_cannot_pass_through_each_other():
    e=Engine(Protection({'track':3000},{},length=150,margin=25),0,rolling_parts={'track'})
    def a():yield Task('east',[[dict(segments=[segment(300,2500,speed=20)])]],0)
    def b():yield Task('west',[[dict(segments=[segment(2500,300,speed=20)])]],0)
    e.add('A',a(),'track',300);e.add('B',b(),'track',2500);e.run(200)
    assert e.positions['B'][1]-e.positions['A'][1]>=175
    assert all(s['speed']<1e-6 for s in e.rolling.states.values())
    assert not e.audit()['occupancy_errors']

def test_braking_planner_respects_physics_and_stop_limit():
    from rolling_motion import prefix
    for speed in [0,1,10,20]:
        for extra in [0,1e-5,.1,10,100,1000]:
            distance=speed*speed/2.2+extra
            for dt in [1,.5,.25]:
                x,v,pieces=prefix(speed,20,distance,dt)
                assert x+v*v/2.2<=distance+1e-7
                assert 0<=v<=20+1e-7
                assert all(-1.1<=p[4]<=1 for p in pieces)
