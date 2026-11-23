from pathlib import Path
import sys
import pytest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from run_physical_baseline import LBaseline
from physical_core import Route

def test_remote_eight_av_train_positions_during_setup():
    sim=LBaseline()
    task=next(sim.program('L023'))
    assert task.label=='initial_8av_storage_to_canarsie'
    assert task.earliest==sim.engine.now

def test_myrtle_wait_is_on_middle_track_and_does_not_lock_mainline():
    sim=LBaseline();start=sim.engine.now;departure=start+600
    first=sim.paths['myrtle_reverse']['phases'][0]['segments'][0]
    sim.engine.add('fixture',sim.myrtle_turnback(departure),first['part_id'],first['from_m'])
    sim.engine.run(start+200)
    assert sim.engine.positions['fixture'][0]=='BMT-Q-3/4::part1'
    through=Route([sim.normal('L19N','L17N')],sim.engine.p)
    assert sim.engine.p.can_acquire('through_train',through.resources)
    sim.engine.run(departure)
    assert sim.engine.moves[-1]['end_s']==pytest.approx(departure-10,abs=1e-5)
    assert sim.engine.positions['fixture'][0]=='BMT-Q-2::part0'
    assert sim.engine.positions['fixture'][1]==pytest.approx(sim.platforms['L17N']['centre_m'])


def test_late_myrtle_turnback_still_requires_full_preparation():
    sim=LBaseline();start=sim.engine.now
    first=sim.paths['myrtle_reverse']['phases'][0]['segments'][0]
    sim.engine.add('fixture',sim.myrtle_turnback(start),first['part_id'],first['from_m'])
    sim.engine.run(start+600)
    a,b=sim.engine.moves
    assert b['motion_start_s']>=a['end_s']+120
    assert not sim.engine.check_body_coverage(.25)['unprotected_body_samples']
