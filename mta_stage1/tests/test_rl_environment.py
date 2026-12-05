import sys
from pathlib import Path
import pytest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from physical_core import Engine,Protection,Task
from rolling_motion import controlled_prefix
from rl_environment import TimedRLEnvironment,collect

class Railway:
    def __init__(self,cutoff=600):
        self.engine=Engine(Protection({'track':4000},{},length=150,margin=25,cell=25),0,rolling_parts={'track'})
        self.cutoff=cutoff;self.records={};self.stops=[]
        self.duties={'vehicle':[dict(instance_id=k,source_trip_id=k,service_epoch_utc_s=0) for k in ['out','back']]}
        self.times={k:[dict(stop_id=f'{k}{i}',arrival_s=offset+i*100) for i in range(3)] for k,offset in [('out',0),('back',200)]}
    def initialize(self):
        def program():
            for trip,points in [('out',[500,1500,2500]),('back',[2500,1500,500])]:
                self.records[trip]=dict(vehicle_id='vehicle',arrival_s=None)
                for i,(a,b) in enumerate(zip(points,points[1:])):
                    yield Task(f'service:{trip}:{i}',[[dict(segments=[dict(part_id='track',from_m=a,to_m=b,length_m=abs(b-a),speed_cap_m_s=20)])]],self.engine.now)
                    self.stops.append(dict(instance_id=trip,stop_id=f'{trip}{i+1}',arrival_s=self.engine.now))
                self.records[trip]['arrival_s']=self.engine.now
        self.engine.add('vehicle',program(),'track',500)

def fast(observations):return {trip:4 for trip in observations}

def test_twenty_second_steps_stop_rewards_and_vehicle_reuse():
    env=TimedRLEnvironment(Railway);transitions=list(collect(env,fast))
    assert all(t['elapsed_s']==20 for t in transitions)
    for trip in ['out','back']:
        rows=[t for t in transitions if t['trip_id']==trip]
        assert sum(t['reward'] for t in rows)==2
        assert sum(t['terminated'] for t in rows)==1
        assert rows[-1]['next_observation'] is None
        assert all(t['observation'].vehicle_id=='vehicle' for t in rows)
    assert len(env.reward_events)==4 and len(env.sim.engine.initial_positions)==1
    assert not env.sim.engine.audit()['occupancy_errors']
    assert not env.sim.engine.check_body_coverage(.25)['unprotected_body_samples']

def test_in_motion_stop_and_resume_respects_acceleration():
    env=TimedRLEnvironment(Railway);env.reset();env.step({'out':4})
    speed=env.observe()['out'].speed_m_s;position=env.sim.engine.positions['vehicle'][1]
    assert speed>0
    result=env.step({'out':0})
    assert result.observations['out'].speed_m_s==0
    assert env.sim.engine.positions['vehicle'][1]>position # braking distance, no teleport
    position=env.sim.engine.positions['vehicle'][1];env.step({'out':0})
    assert env.sim.engine.positions['vehicle'][1]==position
    env.step({'out':4});assert env.sim.engine.positions['vehicle'][1]>position
    assert env.sim.engine.rolling.report()['minimum_stopping_slack_m']>=-1e-4

def test_lower_speed_request_brakes_to_requested_limit():
    distance,speed,pieces=controlled_prefix(20,5,1000,20)
    assert speed==5 and distance>100
    assert min(p[4] for p in pieces)>=-1.1

def test_cutoff_is_truncation_not_success():
    env=TimedRLEnvironment(lambda:Railway(25));rows=list(collect(env,fast))
    assert rows[-1]['elapsed_s']==5 and rows[-1]['truncated'] and not rows[-1]['terminated']
    assert rows[-1]['next_observation'] is not None
    assert not env.reward_events

def test_collection_pause_resumes_without_reset():
    env=TimedRLEnvironment(Railway);first=list(collect(env,fast,max_steps=2));clock=env.sim.engine.now
    rest=list(collect(env,fast))
    assert clock==40 and not first[-1]['truncated']
    assert rest[0]['observation'].time_s==40
    assert sum(t['reward'] for t in first+rest)==4

@pytest.mark.parametrize('action',[True,-1,5,.5,float('nan')])
def test_invalid_actions_are_rejected_without_advancing(action):
    env=TimedRLEnvironment(Railway);env.reset()
    with pytest.raises(ValueError):env.step({'out':action})
    assert env.sim.engine.now==0

def test_reset_repeats_rewards_and_observations():
    env=TimedRLEnvironment(Railway);first=list(collect(env,fast))
    env.reset();assert list(collect(env,fast))==first

def test_stop_request_cannot_bypass_unexpected_stop():
    env=TimedRLEnvironment(Railway);env.reset();env.step({'out':4})
    env.sim.engine.rolling.stop('vehicle',instant=True)
    env.step({'out':4})
    assert env.observe()['out'].speed_m_s==0

def test_maximum_action_cannot_drive_into_a_stationary_train():
    class Blocked(Railway):
        def initialize(self):
            def blocker():
                yield Task('storage',[[dict(segments=[dict(part_id='track',from_m=1200,to_m=1700,length_m=500,speed_cap_m_s=20)])]],10000)
            self.engine.add('blocker',blocker(),'track',1200)
            super().initialize()
    env=TimedRLEnvironment(Blocked);list(collect(env,fast,max_steps=12))
    assert env.sim.engine.positions['vehicle'][1]<1200-150
    assert env.observe()['out'].speed_m_s==0
    assert env.sim.engine.rolling.report()['minimum_stopping_slack_m']>=-1e-4
    assert not env.sim.engine.audit()['occupancy_errors']
    assert not env.reward_events

def test_atomic_movements_allow_only_continue_and_reject_stop():
    class Atomic(Railway):
        def __init__(self):
            super().__init__();self.engine.rolling=None
    env=TimedRLEnvironment(Atomic);obs=env.reset()
    assert obs['out'].action_mask==(False,False,False,False,True)
    with pytest.raises(ValueError):env.step({'out':0})
    env.step({'out':4})
    assert env.observe()['out'].locked_movement

def test_new_trip_cannot_depart_before_its_first_decision():
    env=TimedRLEnvironment(Railway);list(collect(env,fast))
    first_back=next(m for m in env.sim.engine.moves if m['label']=='service:back:0')
    assert first_back['motion_start_s']%20==0
    assert first_back['motion_start_s']>=env.sim.records['out']['arrival_s']

def test_cached_observations_follow_physical_motion_without_history_scans():
    env=TimedRLEnvironment(Railway);env.reset();env.step({'out':4})
    def forbidden(*args):raise AssertionError('Observation scanned entire movement history.')
    env.sim.engine.position_at=forbidden
    observation=env.observe()['out'];state=env.sim.engine.rolling.states['vehicle']
    assert observation.remaining_m==pytest.approx(state['route'].distance-state['x'])
    assert observation.speed_m_s==state['speed']
    env.step({'out':1})
    assert env.observe()['out'].speed_m_s<=observation.speed_m_s
