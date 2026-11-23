import copy
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from run_physical_baseline import LBaseline
from physical_core import Task

def run_arrival(allowance,blocked_fast=False,preferred=None):
    sim=LBaseline();e=sim.engine;t=e.now
    alternatives=[copy.deepcopy(sim.paths[f'8av_arrive_berth{i}']['phases']) for i in [1,2]]
    first=alternatives[0][0]['segments'][0]
    def arriving():yield Task('service:arrival:22',alternatives,t,t+allowance,preferred_choice=preferred)
    def parked():
        if False:yield
    if blocked_fast:
        end=alternatives[1][-1]['segments'][-1]
        e.add('occupied',parked(),end['part_id'],end['to_m'])
    e.add('arriving',arriving(),first['part_id'],first['from_m'])
    e.run(t+200)
    assert not e.check_body_coverage(.25)['unprotected_body_samples']
    return e,t

def test_available_on_time_platform_beats_numbered_first_platform():
    e,t=run_arrival(60)
    move=e.moves[0]
    assert move['choice']==1 # original alternative index, not sorted index
    assert move['end_s']<=t+60

def test_both_on_time_preserves_existing_platform_preference():
    e,t=run_arrival(120)
    assert e.moves[0]['choice']==0
    assert e.moves[0]['end_s']<=t+120

def test_occupied_fast_platform_does_not_prevent_available_safe_arrival():
    e,t=run_arrival(60,blocked_fast=True)
    assert e.moves[0]['choice']==0
    assert e.moves[0]['start_s']==t
    assert 'arriving' in e.completed

def test_terminal_plan_can_keep_fast_platform_free_for_later_trips():
    e,t=run_arrival(60,preferred=0)
    assert e.moves[0]['choice']==0

def test_terminal_plan_never_overrides_an_occupied_platform():
    e,t=run_arrival(60,blocked_fast=True,preferred=1)
    assert e.moves[0]['choice']==0
    assert e.moves[0]['start_s']==t

def test_planned_platform_waits_for_departing_train_instead_of_switching_assignment():
    sim=LBaseline();e=sim.engine;t=e.now
    alternatives=[copy.deepcopy(sim.paths[f'8av_arrive_berth{i}']['phases']) for i in [1,2]]
    start=alternatives[0][0]['segments'][0];end=alternatives[1][-1]['segments'][-1]
    def arriving():yield Task('service:arrival:22',alternatives,t,t+60,preferred_choice=1,preferred_wait_s=120)
    def departing():
        phases=copy.deepcopy(sim.paths['8av_depart_berth2']['phases']);phases[0]['pause_before_s']=0
        yield Task('service:departing:0',[phases],t)
    e.add('arriving',arriving(),start['part_id'],start['from_m'])
    e.add('departing',departing(),end['part_id'],end['to_m'])
    e.run(t+300)
    move=next(m for m in e.moves if m['vehicle_id']=='arriving')
    assert move['choice']==1
    assert t<move['start_s']<=t+120
    assert not e.check_body_coverage(.25)['unprotected_body_samples']

def test_planned_platform_does_not_wait_for_an_occupant_without_a_departure():
    sim=LBaseline();e=sim.engine;t=e.now
    alternatives=[copy.deepcopy(sim.paths[f'8av_arrive_berth{i}']['phases']) for i in [1,2]]
    start=alternatives[0][0]['segments'][0];end=alternatives[1][-1]['segments'][-1]
    def arriving():yield Task('service:arrival:22',alternatives,t,t+60,preferred_choice=1,preferred_wait_s=120)
    def parked():
        if False:yield
    e.add('occupied',parked(),end['part_id'],end['to_m'])
    e.add('arriving',arriving(),start['part_id'],start['from_m'])
    e.run(t+300)
    assert e.moves[0]['choice']==0
    assert e.moves[0]['start_s']==t

def test_planned_platform_does_not_wait_for_departure_not_yet_due():
    sim=LBaseline();e=sim.engine;t=e.now
    alternatives=[copy.deepcopy(sim.paths[f'8av_arrive_berth{i}']['phases']) for i in [1,2]]
    start=alternatives[0][0]['segments'][0];end=alternatives[1][-1]['segments'][-1]
    def arriving():yield Task('service:arrival:22',alternatives,t,t+60,preferred_choice=1,preferred_wait_s=120)
    def departing():
        phases=copy.deepcopy(sim.paths['8av_depart_berth2']['phases']);phases[0]['pause_before_s']=0
        yield Task('service:departing:0',[phases],t+60)
    e.add('arriving',arriving(),start['part_id'],start['from_m'])
    e.add('departing',departing(),end['part_id'],end['to_m'])
    e.run(t+300)
    move=next(m for m in e.moves if m['vehicle_id']=='arriving')
    assert move['choice']==0
    assert move['start_s']==t
