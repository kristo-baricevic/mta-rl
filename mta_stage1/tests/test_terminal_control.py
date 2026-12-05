import sys
from pathlib import Path
import pytest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))

def test_dynamic_plan_respects_slow_section_and_stop():
    from terminal_control import advance_route
    segments=[dict(length_m=150,speed_cap_m_s=20),dict(length_m=100,speed_cap_m_s=4)]
    x=v=0.
    for _ in range(200):
        dx,newv,_=advance_route(segments,x,v,1.,.5)
        assert -1.1*.5-1e-7<=newv-v<=.5+1e-7
        x+=dx;v=newv
        if x>=150-1e-7:assert v<=4+1e-6
        if x>=250-1e-7:break
    assert x==pytest.approx(250) and v==0

def test_reduced_request_brakes_instead_of_instant_speed_change():
    from terminal_control import advance_route
    segments=[dict(length_m=1000,speed_cap_m_s=20)]
    dx,v,_=advance_route(segments,100,20,0,1)
    assert v==pytest.approx(18.9) and dx==pytest.approx(19.45)

def test_v2_holds_pending_departure_without_reserving_route():
    from test_rl_environment import Railway
    from rl_environment import TimedRLEnvironment
    env=TimedRLEnvironment(Railway,control_version='punctuality_v2');env.reset()
    held=set(env.sim.engine.p.held['vehicle']);env.step({'out':0})
    assert env.sim.engine.positions['vehicle']==('track',500)
    assert env.sim.engine.p.held['vehicle']==held
    env.step({'out':4});assert env.sim.engine.positions['vehicle'][1]>500

@pytest.mark.parametrize('action', [0, 4])
def test_departure_request_survives_blocked_exit_until_next_decision(action):
    """A path opening inside a 20-second step must honor the chosen action.

    This isolates the missed departure window behind the East 105 St delay.
    A move request waits safely for clearance/readiness; a hold stays a hold.
    """
    from test_rl_environment import Railway
    from rl_environment import TimedRLEnvironment
    class TerminalRailway(Railway):
        def __init__(self):
            super().__init__();self.engine.rolling.parts=set()
    env=TimedRLEnvironment(TerminalRailway,control_version='punctuality_v3')
    env.reset();e=env.sim.engine
    task,_=e.pending['vehicle'];task.earliest=10
    e.event(10,2,'wake','vehicle',None)
    resource=next(r for r in e.pending_routes['vehicle'][0][0].resources if r not in e.p.owner)
    e.p.acquire('test_reservation',{resource})
    e.event(2,0,'release','test_reservation',resource)
    observation=env.observe()['out']
    assert observation.ready_in_s==10 and not observation.any_physical_exit_clear
    env.step({'out':action})
    if action==4:
        assert e.moves[0]['motion_start_s']==10
        assert e.positions['vehicle'][1]>500
    else:
        assert not e.moves and e.positions['vehicle']==('track',500)
        env.step({'out':4})
        assert e.moves[0]['motion_start_s']==20

def test_lateness_is_charged_before_unfinished_event_and_not_twice():
    from terminal_control import overdue_seconds
    assert overdue_seconds(100,120,110,None)==10
    assert overdue_seconds(120,140,110,125)==5
    assert overdue_seconds(140,160,110,125)==0

def test_terminal_stop_keeps_switch_reserved_and_resume_finishes_safely():
    from physical_core import Engine,Protection,Task
    from terminal_control import ServiceMotion
    p=Protection({'track':2500},{'junction':dict(parts=[],mainline_intervals_m={'track':[700,900]})})
    e=Engine(p,0,rolling_parts={'track'});e.service_motion=ServiceMotion(e)
    def program(name,a,b):
        yield Task('service:'+name+':0',[[dict(segments=[
            dict(part_id='track',from_m=a,to_m=b,length_m=abs(b-a),speed_cap_m_s=10)])]],0)
    e.add('a',program('a',500,1500),'track',500)
    e.add('b',program('b',2000,600),'track',2000)
    e.run(25);assert 'a' in e.service_motion.states and 'b' in e.pending
    e.service_motion.fractions['a']=0;e.run(45)
    position=e.positions['a'];e.run(65)
    assert e.positions['a']==position and p.owner[('switch','junction')]=='a'
    assert 'b' in e.pending
    e.service_motion.fractions['a']=1;e.run(180)
    assert 'a' in e.completed
    assert not e.audit()['occupancy_errors']
    assert not e.check_body_coverage(.5)['unprotected_body_samples']

def test_v2_terminal_departure_hold_and_in_motion_stop_are_available():
    from test_rl_environment import Railway
    from rl_environment import TimedRLEnvironment
    class TerminalRailway(Railway):
        def __init__(self):
            super().__init__();self.engine.rolling.parts=set()
    env=TimedRLEnvironment(TerminalRailway,control_version='punctuality_v2')
    assert all(env.reset()['out'].action_mask)
    env.step({'out':0});assert not env.sim.engine.moves
    env.step({'out':4});assert env.observe()['out'].speed_m_s>0
    env.step({'out':0});assert env.observe()['out'].speed_m_s==0
    assert not env.observe()['out'].locked_movement

def test_v2_rewards_departure_hold_lateness_without_waiting_for_completion():
    from test_rl_environment import Railway
    from rl_environment import TimedRLEnvironment
    env=TimedRLEnvironment(Railway,control_version='punctuality_v2');env.reset()
    assert env.step({'out':0}).rewards['out']==pytest.approx(-20/60)
    assert env.step({'out':0}).rewards['out']==pytest.approx(-20/60)

def test_completed_trip_reward_equals_stops_minus_departure_and_arrival_lateness():
    from test_rl_environment import Railway
    from rl_environment import TimedRLEnvironment
    env=TimedRLEnvironment(Railway,control_version='punctuality_v2');obs=env.reset();reward=0.
    for step in range(30):
        result=env.step({k:(0 if step<4 else 4) for k in obs})
        reward+=result.rewards.get('out',0);obs=result.observations
        if result.terminated.get('out'):break
    expected_lateness=sum(max(0,t-index*100) for (trip,index),t in env.departures.items() if trip=='out')
    expected_lateness+=sum(max(0,t-(index+1)*100) for (trip,index),t in env.arrivals.items() if trip=='out')
    assert expected_lateness>0
    assert reward==pytest.approx(2-expected_lateness/60)

def test_multiphase_terminal_keeps_mandatory_pause_and_body_protection():
    from physical_core import Engine,Protection,Task
    from terminal_control import ServiceMotion
    e=Engine(Protection({'track':2500},{}),0);e.service_motion=ServiceMotion(e)
    def program():
        phases=[dict(segments=[dict(part_id='track',from_m=a,to_m=b,length_m=abs(b-a),speed_cap_m_s=10)],pause_before_s=pause)
                for a,b,pause in [(500,1000,0),(1000,1500,25)]]
        yield Task('service:test:0',[phases],0)
    e.add('a',program(),'track',500);e.run(200)
    assert 'a' in e.completed and len(e.trajectories)==2
    assert e.trajectories[1][1]>=e.trajectories[0][2]+25
    assert not e.check_body_coverage(.5)['unprotected_body_samples']

def test_terminal_emergency_stop_overrides_later_speed_requests():
    from test_rl_environment import Railway
    from rl_environment import TimedRLEnvironment
    class TerminalRailway(Railway):
        def __init__(self):
            super().__init__();self.engine.rolling.parts=set()
    env=TimedRLEnvironment(TerminalRailway,control_version='punctuality_v2');env.reset()
    env.step({'out':4});env.sim.engine.event(25,0,'emergency_stop','vehicle',dict(instant=False))
    env.step({'out':4});env.step({'out':4})
    position=env.sim.engine.positions['vehicle'];env.step({'out':4})
    assert env.sim.engine.positions['vehicle']==position
    assert env.observe()['out'].speed_m_s==0
