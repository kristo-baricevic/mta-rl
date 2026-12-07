"""Tests for fixed prescribed background services at modeled boundaries."""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))

from background_services import (
    BACKGROUND_CLASSES,
    CORRIDOR_SPECS,
    BackgroundBoundaryManager,
    classify_gtfs_trip,
)
from controller_interface import FollowTimetable
from expanded_coordination import ExpandedCoordinator
from expanded_rolling import ExpandedRolling
from physical_core import Engine, Protection, Task
from rail_environment import RailEnvironment


def _seg(part, a, b, speed=20.0):
    return {
        'part_id': part,
        'from_m': float(a),
        'to_m': float(b),
        'length_m': abs(float(b) - float(a)),
        'speed_cap_m_s': float(speed),
    }


def _make_engine(lengths, vehicle_lengths, *, traffic_directions=None, groups=None, reversal_spans=None):
    all_v = set(vehicle_lengths)
    p = Protection(
        lengths,
        groups or {},
        length=150.0,
        margin=25.0,
        cell=25.0,
        vehicle_lengths=vehicle_lengths,
        path_local_margin=all_v,
    )
    kin = {v: {'acceleration': 1.0, 'braking': 1.1} for v in all_v}
    e = Engine(p, 0.0, rolling_parts=set(), step_s=1.0, vehicle_kinematics=kin)
    e.rolling = ExpandedRolling(e, set(), all_v)
    dirs = traffic_directions or {part: {1} for part in lengths}
    e.coordinator = ExpandedCoordinator(e, all_v, None, {}, dirs, dirs, reversal_spans=reversal_spans or {})
    return e


def test_shared_section_single_occupancy_record():
    """Controlled and background trains sharing a section contend on one Protection record."""
    e = _make_engine(
        {'SHARED': 2600.0},
        {'C1': 180.0, 'BG1': 180.0},
        traffic_directions={'SHARED': {1}},
    )
    c1_done = []

    def controlled():
        res = yield Task('service:C1:0', [[{'segments': [_seg('SHARED', 200.0, 2300.0)]}]], 0.0, 150.0)
        c1_done.append(res['end_s'])

    e.add('C1', controlled(), 'SHARED', 200.0)

    patterns = {
        'D_S_exp': {
            'variant': 'D_S_exp',
            'service': 'D',
            'legs': [{'segments': [_seg('SHARED', 200.0, 1700.0)]}],
        }
    }
    trips = [{
        'background_trip_id': 'bg:D1',
        'vehicle_id': 'BG1',
        'service': 'D',
        'variant': 'D_S_exp',
        'source_trip_ids': ['2026-11-15|D1'],
        'entry_boundary': {'part_id': 'SHARED', 'centre_m': 200.0, 'stop_id': 'ENTRY'},
        'exit_boundary': {'part_id': 'SHARED', 'centre_m': 1700.0, 'stop_id': 'EXIT'},
        'scheduled_entry_s': 20.0,
        'scheduled_exit_s': 130.0,
        'stops': [
            {'platform': 'ENTRY', 'arrival_s': 20.0, 'departure_s': 20.0},
            {'platform': 'EXIT', 'arrival_s': 130.0, 'departure_s': 130.0},
        ],
    }]
    mgr = BackgroundBoundaryManager(e, patterns, trips, minimum_stop_s=10.0)
    e.boundary_manager = mgr

    e.run(300.0)

    # Both trains used the exact same shared cells without overlap.
    audit = e.audit()
    assert audit['occupancy_errors'] == []
    body = e.check_body_coverage()
    assert body['unprotected_body_samples'] == []
    assert body['motion_bounds_errors'] == []
    assert e.rolling.speed_errors == []

    # Both C1 and BG1 held intervals on the same physical cell resource.
    owners_on_shared = {v for r, _, _, v in e.p.intervals if r[0] == 'cell' and r[1] == 'SHARED' and r[2] == 20}
    assert owners_on_shared == {'C1', 'BG1'}

    # BG1 exited cleanly and released all resources, while C1 completed its trip.
    assert len(c1_done) == 1
    assert 'BG1' not in e.positions
    assert 'BG1' not in set(e.p.owner.values())
    rep = mgr.report()
    assert rep['admitted'] == 1
    assert rep['completed'] == 1
    assert rep['active'] == 0


def test_delayed_background_entry_queues_outside_boundary():
    """Delayed background trips queue outside the boundary instead of overlapping."""
    e = _make_engine(
        {'BOUNDARY': 2600.0},
        {'BLOCKER': 180.0, 'BG1': 180.0, 'BG2': 180.0},
        traffic_directions={'BOUNDARY': {1}},
    )

    def blocker():
        # Hold the entry boundary occupied until t=60, then depart past the exit boundary.
        yield Task('service:BLOCKER:0', [[{'segments': [_seg('BOUNDARY', 200.0, 2300.0)]}]], 60.0, 220.0)

    e.add('BLOCKER', blocker(), 'BOUNDARY', 200.0)

    patterns = {
        'B_S': {
            'variant': 'B_S',
            'service': 'B',
            'legs': [{'segments': [_seg('BOUNDARY', 200.0, 1700.0)]}],
        }
    }
    trips = [
        {
            'background_trip_id': 'bg:B1',
            'vehicle_id': 'BG1',
            'service': 'B',
            'variant': 'B_S',
            'source_trip_ids': ['2026-11-16|B1'],
            'entry_boundary': {'part_id': 'BOUNDARY', 'centre_m': 200.0, 'stop_id': 'D13S'},
            'exit_boundary': {'part_id': 'BOUNDARY', 'centre_m': 1700.0, 'stop_id': 'D28S'},
            'scheduled_entry_s': 10.0,
            'scheduled_exit_s': 120.0,
            'stops': [
                {'platform': 'D13S', 'arrival_s': 10.0, 'departure_s': 10.0},
                {'platform': 'D28S', 'arrival_s': 120.0, 'departure_s': 120.0},
            ],
        },
        {
            'background_trip_id': 'bg:B2',
            'vehicle_id': 'BG2',
            'service': 'B',
            'variant': 'B_S',
            'source_trip_ids': ['2026-11-16|B2'],
            'entry_boundary': {'part_id': 'BOUNDARY', 'centre_m': 200.0, 'stop_id': 'D13S'},
            'exit_boundary': {'part_id': 'BOUNDARY', 'centre_m': 1700.0, 'stop_id': 'D28S'},
            'scheduled_entry_s': 30.0,
            'scheduled_exit_s': 140.0,
            'stops': [
                {'platform': 'D13S', 'arrival_s': 30.0, 'departure_s': 30.0},
                {'platform': 'D28S', 'arrival_s': 140.0, 'departure_s': 140.0},
            ],
        },
    ]
    mgr = BackgroundBoundaryManager(e, patterns, trips, minimum_stop_s=10.0)
    e.boundary_manager = mgr

    # At t=50, BLOCKER is still parked at 200m; both BG1 and BG2 must remain outside.
    e.run(50.0)
    assert 'BG1' not in e.positions
    assert 'BG2' not in e.positions
    mid = mgr.report()
    assert mid['queued_at_cutoff'] == 2
    assert mid['admitted'] == 0
    assert mid['max_queue_depth_by_boundary']['BOUNDARY@200.0'] == 2

    # After t=60, BLOCKER clears and BG1 then BG2 enter in strict FIFO order.
    e.run(400.0)
    assert e.audit()['occupancy_errors'] == []
    assert e.check_body_coverage()['unprotected_body_samples'] == []
    rec1 = mgr.records['bg:B1']
    rec2 = mgr.records['bg:B2']
    assert rec1['queued_at_boundary'] is True
    assert rec2['queued_at_boundary'] is True
    assert rec1['admitted_s'] > 60.0
    assert rec2['admitted_s'] > rec1['admitted_s']
    assert rec1['boundary_wait_s'] > 50.0
    assert rec2['boundary_wait_s'] > 30.0
    assert rec1['completed_s'] is not None and rec2['completed_s'] is not None


def test_opposing_moving_train_holds_background_at_boundary():
    """An opposing train approaching the boundary holds background entry outside until clear."""
    e = _make_engine(
        {'APPROACH': 2000.0},
        {'OPPOSING': 180.0, 'BG1': 180.0},
        traffic_directions={'APPROACH': {-1, 1}},
    )

    def opposing_train():
        # Travels in -1 direction from 1700m toward 200m (opposing BG1's +1 entry).
        yield Task('expanded_empty:opp', [[{'segments': [_seg('APPROACH', 1700.0, 200.0)]}]], 0.0, pace_to_target=False)

    e.add('OPPOSING', opposing_train(), 'APPROACH', 1700.0)

    patterns = {
        'D_S_exp': {
            'variant': 'D_S_exp',
            'service': 'D',
            'legs': [{'segments': [_seg('APPROACH', 200.0, 1700.0)]}],
        }
    }
    trips = [{
        'background_trip_id': 'bg:D_OPP',
        'vehicle_id': 'BG1',
        'service': 'D',
        'variant': 'D_S_exp',
        'source_trip_ids': ['2026-11-15|D_OPP'],
        'entry_boundary': {'part_id': 'APPROACH', 'centre_m': 200.0, 'stop_id': 'D13S'},
        'exit_boundary': {'part_id': 'APPROACH', 'centre_m': 1700.0, 'stop_id': 'A15S'},
        'scheduled_entry_s': 15.0,
        'scheduled_exit_s': 150.0,
        'stops': [
            {'platform': 'D13S', 'arrival_s': 15.0, 'departure_s': 15.0},
            {'platform': 'A15S', 'arrival_s': 150.0, 'departure_s': 150.0},
        ],
    }]
    mgr = BackgroundBoundaryManager(e, patterns, trips, minimum_stop_s=10.0)
    e.boundary_manager = mgr

    # While OPPOSING is mid-track at t=30, BG1 must NOT spawn head-on in front of it.
    e.run(30.0)
    assert 'BG1' not in e.positions
    assert mgr.records['bg:D_OPP']['queued_at_boundary'] is True
    assert e.audit()['occupancy_errors'] == []


def test_background_excluded_from_rail_environment_decisions():
    """Background trips never appear in controller DecisionBatch observations."""

    class MiniSim:
        def __init__(self):
            self.cutoff = 250.0
            self.engine = _make_engine(
                {'TRACK': 2600.0},
                {'C1': 180.0, 'BG1': 180.0},
                traffic_directions={'TRACK': {1}},
            )
            self.background_vehicles = {'BG1'}
            self.records = {}

        def initialize(self):
            def c1():
                yield Task('service:C1:0', [[{'segments': [_seg('TRACK', 500.0, 2300.0)]}]], 0.0, 130.0)

            self.engine.add('C1', c1(), 'TRACK', 500.0)
            patterns = {
                'D_S_exp': {
                    'variant': 'D_S_exp',
                    'service': 'D',
                    'legs': [{'segments': [_seg('TRACK', 200.0, 1700.0)]}],
                }
            }
            trips = [{
                'background_trip_id': 'bg:D1',
                'vehicle_id': 'BG1',
                'service': 'D',
                'variant': 'D_S_exp',
                'source_trip_ids': ['2026-11-15|D1'],
                'entry_boundary': {'part_id': 'TRACK', 'centre_m': 200.0, 'stop_id': 'ENTRY'},
                'exit_boundary': {'part_id': 'TRACK', 'centre_m': 1700.0, 'stop_id': 'EXIT'},
                'scheduled_entry_s': 0.0,
                'scheduled_exit_s': 120.0,
                'stops': [
                    {'platform': 'ENTRY', 'arrival_s': 0.0, 'departure_s': 0.0},
                    {'platform': 'EXIT', 'arrival_s': 120.0, 'departure_s': 120.0},
                ],
            }]
            self.boundary_manager = BackgroundBoundaryManager(self.engine, patterns, trips)
            self.engine.boundary_manager = self.boundary_manager

    env = RailEnvironment(simulator_factory=MiniSim)
    controller = FollowTimetable()
    batch = env.reset()
    seen_decision_vehicles = set()
    while not env.done:
        seen_decision_vehicles.update(t.vehicle_id for t in batch.trains)
        batch = env.step(controller.act(batch)).decisions

    assert 'C1' in seen_decision_vehicles
    assert 'BG1' not in seen_decision_vehicles
    assert env.sim.boundary_manager.report()['completed'] == 1
    assert env.sim.engine.audit()['occupancy_errors'] == []


def test_h_roundtrip_two_berth_turnaround_with_study_train():
    """H shuttle pulls out of pocket, uses Track 2 when Track 1 is occupied, and returns to pocket."""
    lengths = {'POCKET': 300.0, 'SOUTH': 2000.0, 'NORTH': 2000.0}
    groups = {
        'g_bc': {'parts': [], 'mainline_intervals_m': {'POCKET': (220.0, 300.0), 'NORTH': (100.0, 200.0), 'SOUTH': (100.0, 200.0)}},
        'g_rp': {'parts': [], 'mainline_intervals_m': {'SOUTH': (1500.0, 1700.0), 'NORTH': (1500.0, 1700.0)}},
    }
    e = _make_engine(
        lengths,
        {'A1': 180.0, 'BG_H1': 91.44},
        traffic_directions={'POCKET': {-1, 1}, 'SOUTH': {1}, 'NORTH': {-1}},
        groups=groups,
        reversal_spans={'SOUTH': [(1500.0, 1950.0)], 'NORTH': [(100.0, 300.0)]},
    )

    # Study A train sits parked on Track 1 (SOUTH@1850), forcing H to use Track 2 (NORTH@1850).
    def a_parked():
        yield Task('service:A1:wait', [[{'segments': [_seg('SOUTH', 1850.0, 1860.0)]}]], 9999.0, 10000.0)

    e.add('A1', a_parked(), 'SOUTH', 1850.0)

    patterns = {
        'H_roundtrip': {
            'variant': 'H_roundtrip',
            'service': 'H',
            'pull_out': {'segments': [_seg('POCKET', 125.0, 300.0, 8.0), _seg('SOUTH', 150.0, 300.0, 8.0)]},
            'outbound_legs': [
                {'segments': [_seg('SOUTH', 300.0, 1200.0, 20.0)]},
                {'segments': [_seg('SOUTH', 1200.0, 1850.0, 20.0)]},
            ],
            'outbound_alt_final_leg': {
                'segments': [_seg('SOUTH', 1200.0, 1600.0, 15.0), _seg('NORTH', 1600.0, 1850.0, 8.0)]
            },
            'return_legs': [
                {'segments': [_seg('NORTH', 1850.0, 1200.0, 20.0)]},
                {'segments': [_seg('NORTH', 1200.0, 300.0, 20.0)]},
            ],
            'return_direct_first_leg': {
                'segments': [_seg('SOUTH', 1850.0, 1550.0, 8.0), _seg('NORTH', 1550.0, 1200.0, 15.0)]
            },
            'pull_in': {'segments': [_seg('NORTH', 300.0, 150.0, 8.0), _seg('POCKET', 300.0, 125.0, 8.0)]},
        }
    }
    trips = [{
        'background_trip_id': 'bg:H1',
        'vehicle_id': 'BG_H1',
        'service': 'H',
        'variant': 'H_roundtrip',
        'source_trip_ids': ['2026-11-15|H1S', '2026-11-15|H1N'],
        'entry_boundary': {'part_id': 'POCKET', 'centre_m': 125.0, 'stop_id': 'H04_POCKET'},
        'exit_boundary': {'part_id': 'POCKET', 'centre_m': 125.0, 'stop_id': 'H04_POCKET'},
        'scheduled_entry_s': 0.0,
        'scheduled_exit_s': 600.0,
        'outbound_stops': [
            {'platform': 'H04S', 'arrival_s': 40.0, 'departure_s': 40.0},
            {'platform': 'H14S', 'arrival_s': 110.0, 'departure_s': 120.0},
            {'platform': 'H15S', 'arrival_s': 190.0, 'departure_s': 190.0},
        ],
        'return_stops': [
            {'platform': 'H15N', 'arrival_s': 320.0, 'departure_s': 320.0},
            {'platform': 'H14N', 'arrival_s': 390.0, 'departure_s': 400.0},
            {'platform': 'H04N', 'arrival_s': 470.0, 'departure_s': 470.0},
        ],
    }]
    mgr = BackgroundBoundaryManager(e, patterns, trips, minimum_stop_s=10.0, terminal_prep_s=60.0)
    e.boundary_manager = mgr

    e.run(700.0)

    assert e.audit()['occupancy_errors'] == []
    assert e.check_body_coverage()['unprotected_body_samples'] == []
    assert mgr.report()['completed'] == 1
    # Verify H took Track 2 (choice=1) on final outbound leg because A1 occupied Track 1.
    out_final = [m for m in e.moves if m['label'] == 'background:bg:H1:out:1']
    assert len(out_final) == 1 and out_final[0]['choice'] == 1
    assert 'BG_H1' not in e.positions


def test_classify_gtfs_trip_variants():
    """All B, D express/local, and H trip stop patterns map cleanly to boundary variants."""
    assert set(BACKGROUND_CLASSES) == {'B', 'D', 'H'}
    for variant, spec in CORRIDOR_SPECS.items():
        rows = [{'stop_id': s} for s in ['EXT_PRE'] + spec['stops'] + ['EXT_POST']]
        out = classify_gtfs_trip(spec['service'], rows)
        assert out is not None
        assert out[0] == variant
        assert [r['stop_id'] for r in out[1]] == spec['stops']

    h_s = classify_gtfs_trip('H', [{'stop_id': s} for s in ['H04S', 'H12S', 'H13S', 'H14S', 'H15S']])
    h_n = classify_gtfs_trip('H', [{'stop_id': s} for s in ['H15N', 'H14N', 'H13N', 'H12N', 'H04N']])
    assert h_s[0] == 'H_S' and h_n[0] == 'H_N'
    assert classify_gtfs_trip('7', [{'stop_id': '701S'}]) is None


def test_shared_entry_exit_pocket_handoff_preserves_body_coverage():
    """Waiting next shuttle entering the exact exit pocket preserves 100% body coverage."""
    e = _make_engine(
        {'POCKET': 300.0, 'SOUTH': 1200.0, 'NORTH': 1200.0},
        {'BG_H1': 91.44, 'BG_H2': 91.44},
        traffic_directions={'POCKET': {-1, 1}, 'SOUTH': {1}, 'NORTH': {-1}},
    )
    patterns = {
        'H_roundtrip': {
            'variant': 'H_roundtrip',
            'service': 'H',
            'pull_out': {'segments': [_seg('POCKET', 125.0, 300.0, 10.0), _seg('SOUTH', 100.0, 250.0, 10.0)]},
            'outbound_legs': [{'segments': [_seg('SOUTH', 250.0, 900.0, 20.0)]}],
            'outbound_alt_final_leg': {'segments': [_seg('SOUTH', 250.0, 700.0, 15.0), _seg('NORTH', 700.0, 900.0, 10.0)]},
            'return_legs': [{'segments': [_seg('NORTH', 900.0, 250.0, 20.0)]}],
            'return_direct_first_leg': {'segments': [_seg('SOUTH', 900.0, 700.0, 10.0), _seg('NORTH', 700.0, 250.0, 15.0)]},
            'pull_in': {'segments': [_seg('NORTH', 250.0, 100.0, 10.0), _seg('POCKET', 300.0, 125.0, 10.0)]},
        }
    }
    # BG_H2 is scheduled right while BG_H1 is pulling back into POCKET, forcing a tight handoff.
    trips = [
        {
            'background_trip_id': 'bg:H1',
            'vehicle_id': 'BG_H1',
            'service': 'H',
            'variant': 'H_roundtrip',
            'source_trip_ids': ['H1S', 'H1N'],
            'entry_boundary': {'part_id': 'POCKET', 'centre_m': 125.0, 'stop_id': 'H04_POCKET'},
            'exit_boundary': {'part_id': 'POCKET', 'centre_m': 125.0, 'stop_id': 'H04_POCKET'},
            'scheduled_entry_s': 0.0,
            'scheduled_exit_s': 300.0,
            'outbound_stops': [
                {'platform': 'H04S', 'arrival_s': 40.0, 'departure_s': 40.0},
                {'platform': 'H15S', 'arrival_s': 90.0, 'departure_s': 90.0},
            ],
            'return_stops': [
                {'platform': 'H15N', 'arrival_s': 160.0, 'departure_s': 160.0},
                {'platform': 'H04N', 'arrival_s': 210.0, 'departure_s': 210.0},
            ],
        },
        {
            'background_trip_id': 'bg:H2',
            'vehicle_id': 'BG_H2',
            'service': 'H',
            'variant': 'H_roundtrip',
            'source_trip_ids': ['H2S', 'H2N'],
            'entry_boundary': {'part_id': 'POCKET', 'centre_m': 125.0, 'stop_id': 'H04_POCKET'},
            'exit_boundary': {'part_id': 'POCKET', 'centre_m': 125.0, 'stop_id': 'H04_POCKET'},
            'scheduled_entry_s': 240.0,
            'scheduled_exit_s': 550.0,
            'outbound_stops': [
                {'platform': 'H04S', 'arrival_s': 290.0, 'departure_s': 290.0},
                {'platform': 'H15S', 'arrival_s': 340.0, 'departure_s': 340.0},
            ],
            'return_stops': [
                {'platform': 'H15N', 'arrival_s': 410.0, 'departure_s': 410.0},
                {'platform': 'H04N', 'arrival_s': 460.0, 'departure_s': 460.0},
            ],
        },
    ]
    mgr = BackgroundBoundaryManager(e, patterns, trips, minimum_stop_s=10.0, terminal_prep_s=60.0)
    e.boundary_manager = mgr
    e.run(700.0)

    assert mgr.report()['completed'] == 2
    assert e.audit()['occupancy_errors'] == []
    assert e.check_body_coverage()['unprotected_body_samples'] == []
    assert mgr.records['bg:H2']['admitted_s'] >= mgr.records['bg:H1']['completed_s'] + 1.0 - 1e-6

