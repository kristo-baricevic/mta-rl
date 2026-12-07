from pathlib import Path
import sys
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from expanded_baseline import ExpandedBaseline, compare_inwood_entry_times


def test_selects_the_choice_that_lets_the_next_train_enter_first():
    arrival = 1794769448.2451375
    request = 1794768600
    storage = [
        dict(pause_before_s=120, motion_seconds=49.2869),
        dict(pause_before_s=120, motion_seconds=158.3646),
    ]
    direct = [dict(pause_before_s=0, motion_seconds=101.7695)]
    decision = compare_inwood_entry_times(request, storage, arrival, direct, 1794769770)
    assert decision['direct_entry_s'] == pytest.approx(1794769871.7695)
    assert decision['storage_entry_s'] == pytest.approx(1794769895.897)
    assert decision['direct_entry_s'] < decision['storage_entry_s']


def test_keep_storage_when_it_does_not_delay_the_next_train():
    storage = [dict(pause_before_s=0, motion_seconds=10)]
    direct = [dict(pause_before_s=0, motion_seconds=20)]
    assert compare_inwood_entry_times(0, storage, 0, direct, 0) is None
    assert compare_inwood_entry_times(0, direct, 0, direct, 0) is None


def test_keep_storage_if_the_next_train_will_not_reach_inwood_until_both_moves_finish():
    storage = [dict(pause_before_s=0, motion_seconds=30)]
    direct = [dict(pause_before_s=0, motion_seconds=10)]
    assert compare_inwood_entry_times(100, storage, 0, direct, 0) is None


def test_only_an_approved_same_berth_path_can_replace_a_storage_trip():
    incoming = dict(id='in', pattern_id='north')
    following = dict(trip_id='out', movement_id='turn')
    berth = dict(part_id='terminal', centre_m=10.)
    departure = dict(physical_berth_source='A02N', gtfs_departure_platform='A02S',
        preparation_seconds=120, departure_position=berth, first_leg=dict(phases=[dict(motion_seconds=60)]))
    class Library:
        def get(self, _):
            return dict(phases=[dict(pause_before_s=0, motion_seconds=200)])
    sim = SimpleNamespace(departures={'turn':departure}, between={'out':dict(mode='via_storage',entry_id='yard')},
        service_legs={'north':[dict(segments=[dict(part_id='terminal', to_m=10.)])]},
        records={'out':dict(requested_departure_s=240), 'other':dict(arrival_s=None)},
        inwood_requests=[(245,'other','arrival_s')],library=Library(),
        inwood_request_time=lambda _trip_id, now:now)
    assert ExpandedBaseline.inwood_turn(sim, incoming, following, 100) is None
    decision=ExpandedBaseline.inwood_turn(sim, incoming, following, 150)
    assert decision and decision['direct_entry_s']<decision['storage_entry_s']
    sim.records['other']['arrival_s'] = 95
    assert ExpandedBaseline.inwood_turn(sim, incoming, following, 100) is None
    berth['centre_m'] += 1
    assert ExpandedBaseline.inwood_turn(sim, incoming, following, 150) is None
    sim.departures.clear()
    assert ExpandedBaseline.inwood_turn(sim, incoming, following, 150) is None


def test_estimates_an_active_inbound_train_from_its_current_service_leg():
    trip_id='next'; task=SimpleNamespace(label='service:next:0',earliest=105)
    sim=SimpleNamespace(records={'next':dict(vehicle_id='V1')},
        trips={'next':dict(pattern_id='p',stops=[
            dict(departure_s=90),dict(departure_s=130),dict(departure_s=180),dict(departure_s=240)])},
        service_legs={'p':[dict(motion_seconds=20),dict(motion_seconds=30),dict(motion_seconds=40)]},
        engine=SimpleNamespace(rolling=SimpleNamespace(states={}),pending={'V1':(task,100)}),
        op={'minimum_station_stop':10})
    assert ExpandedBaseline.inwood_request_time(sim,trip_id,100)==180
