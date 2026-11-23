from pathlib import Path
import sys
import pytest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))

def test_single_train_separates_path_shortfall_from_waiting():
    from terminal_demonstration import single_train
    fast=single_train(2);cross=single_train(1)
    assert fast['arrival_late_s']==0
    assert cross['arrival_late_s']==pytest.approx(28.53025,abs=.001)
    for result in [fast,cross]:
        assert result['arrival_blocked_s']==0
        assert result['departure_blocked_s']==0
        assert result['departure_s']>=result['arrival_s']+120
        assert result['outgoing_late_s']==0
        assert not result['audit']['occupancy_errors']

def test_two_trains_distinguish_parallel_tracks_from_conflicting_crossover():
    from terminal_demonstration import two_trains
    parallel=two_trains(1);crossing=two_trains(2)
    assert parallel['incoming_wait_s']==0
    assert crossing['incoming_wait_s']>0
    assert crossing['incoming_delay_s']>0
    assert crossing['blocking_vehicles']==['A']
    assert not parallel['audit']['occupancy_errors']
    assert not crossing['audit']['occupancy_errors']
