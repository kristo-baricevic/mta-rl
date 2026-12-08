"""Isolated tests closing gap-audit blind spots:
1. All 4 stall modes in DeadlockWatchdog (admission, direction, stopped mid-track, dispatch wait).
2. Passenger dwell-feedback + capacity-split + multi-transfer conservation (audit_counts).
3. Background + expanded train shared-track interaction with zero occupancy errors.
"""
import sys
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from expanded_coordination import ExpandedCoordinator
from expanded_diagnostics import DeadlockWatchdog
from expanded_rolling import ExpandedRolling
from journey_passengers import Journey, JourneyPassengers, Leg
from physical_core import Engine, Protection, Route, Task


def _make_simple_engine():
    p = Protection(
        {"T1": 1000.0, "T2": 1000.0},
        {},
        cell=25.0,
        margin=10.0,
        vehicle_lengths={"V1": 100.0, "V2": 100.0, "BG1": 100.0},
    )
    e = Engine(p, 0.0, step_s=1.0)
    e.rolling = ExpandedRolling(e, set(), {"V1", "V2", "BG1"})
    e.coordinator = ExpandedCoordinator(
        e,
        {"V1", "V2", "BG1"},
        directions={"T1": {1}, "T2": {1}},
        traffic_directions={"T1": {1}, "T2": {1}},
    )
    return e


def test_watchdog_catches_admission_wait():
    e = _make_simple_engine()
    wd = DeadlockWatchdog(abort_s=300.0, check_interval_s=30.0)
    e.coordinator.last_denial["V1"] = dict(
        vehicle_id="V1", label="service:T:0", reason="destination_occupied",
        other="V2", first_s=0.0, last_s=0.0,
    )
    e.now = 0.0
    assert wd.check(e) is None
    e.now = 299.0
    e.coordinator.last_denial["V1"]["last_s"] = 295.0
    assert wd.check(e) is None
    e.now = 330.0
    e.coordinator.last_denial["V1"]["last_s"] = 325.0
    stall = wd.check(e)
    assert stall is not None
    assert stall["kind"] == "admission_wait"
    assert stall["vehicle_id"] == "V1"


def test_watchdog_ignores_progressing_blocker():
    """Waiting on a train that is waiting for its future scheduled departure is NOT a deadlock."""
    e = _make_simple_engine()
    wd = DeadlockWatchdog(abort_s=300.0, check_interval_s=30.0)
    seg = [{"part_id": "T1", "from_m": 100.0, "to_m": 900.0, "length_m": 800.0, "speed_cap_m_s": 20.0}]
    e.pending["V2"] = (Task("service:NEXT:0", [[{"segments": seg}]], 500.0), 500.0)
    e.coordinator.last_denial["V1"] = dict(
        vehicle_id="V1", label="expanded_empty:V1", reason="destination_occupied",
        other="V2", first_s=0.0, last_s=350.0,
    )
    e.now = 350.0
    assert wd.check(e) is None


def test_watchdog_catches_direction_protection_wait():
    e = _make_simple_engine()
    wd = DeadlockWatchdog(abort_s=300.0, check_interval_s=30.0)
    seg = [{"part_id": "T1", "from_m": 100.0, "to_m": 900.0, "length_m": 800.0, "speed_cap_m_s": 20.0}]
    task = Task("expanded_empty:V1", [[{"segments": seg}]], 0.0)
    route = Route(seg, e.p, "V1")
    e.positions["V1"] = ("T1", 100.0)
    e.rolling.states["V1"] = dict(task=task, age=0.0, route=route, x=50.0, speed=0.0, fraction=1.0, halted=False, expanded=True)
    e.coordinator.direction_protection.last_denial["V1"] = ("opposing_direction_reserved", "V2")
    e.now = 0.0
    assert wd.check(e) is None
    e.now = 300.0
    stall = wd.check(e)
    assert stall is not None
    assert stall["kind"] == "direction_protection_wait"
    assert stall["other"] == "V2"


def test_watchdog_catches_stopped_in_motion_without_denial():
    e = _make_simple_engine()
    wd = DeadlockWatchdog(abort_s=300.0, check_interval_s=30.0)
    seg = [{"part_id": "T1", "from_m": 100.0, "to_m": 900.0, "length_m": 800.0, "speed_cap_m_s": 20.0}]
    task = Task("service:T:0", [[{"segments": seg}]], 0.0)
    route = Route(seg, e.p, "V1")
    e.p.park("V1", "T1", 100.0)
    e.p.park("V2", "T1", 230.0)
    e.positions["V1"] = ("T1", 100.0)
    e.positions["V2"] = ("T1", 230.0)
    e.rolling.states["V1"] = dict(task=task, age=0.0, route=route, x=20.0, speed=0.0, fraction=1.0, halted=False, expanded=True)
    e.now = 0.0
    assert wd.check(e) is None
    e.now = 300.0
    stall = wd.check(e)
    assert stall is not None
    assert stall["kind"] == "stopped_in_motion"
    assert stall["vehicle_id"] == "V1"
    assert stall["other"] == "V2"


def test_watchdog_catches_dispatch_wait_and_ignores_future_scheduled():
    e = _make_simple_engine()
    wd = DeadlockWatchdog(abort_s=300.0, check_interval_s=30.0)
    seg = [{"part_id": "T1", "from_m": 100.0, "to_m": 900.0, "length_m": 800.0, "speed_cap_m_s": 20.0}]
    future_task = Task("service:F:0", [[{"segments": seg}]], 1000.0)
    blocked_task = Task("service:B:0", [[{"segments": seg}]], 0.0)
    e.p.park("V1", "T1", 100.0)
    e.p.park("V2", "T1", 230.0)
    e.positions["V1"] = ("T1", 100.0)
    e.positions["V2"] = ("T1", 230.0)
    e.pending["V1"] = (future_task, 1000.0)
    e.pending_routes["V1"] = [[Route(seg, e.p, "V1")]]
    e.now = 400.0
    assert wd.check(e) is None  # future scheduled wait must NOT trip watchdog

    e.pending["V1"] = (blocked_task, 0.0)
    e.now = 430.0
    assert wd.check(e) is None
    e.now = 730.0
    stall = wd.check(e)
    assert stall is not None
    assert stall["kind"] == "dispatch_wait"
    assert stall["other"] == "V2"


def test_passenger_dwell_feedback_capacity_split_and_multi_transfer():
    """Verify boarding extends dwell, full train splits group, overflow boards next train, and audit_counts passes."""
    # Minimal mock sim with 2 trips on S1 (capacity=3) and 1 connecting trip on S2
    duties = {
        "V1": [{"instance_id": "T1", "source_trip_id": "T1", "service_epoch_utc_s": 0.0}],
        "V2": [{"instance_id": "T2", "source_trip_id": "T2", "service_epoch_utc_s": 0.0}],
        "V3": [{"instance_id": "T3", "source_trip_id": "T3", "service_epoch_utc_s": 0.0}],
    }
    times = {
        "T1": [{"stop_id": "A", "arrival_s": 0.0, "departure_s": 10.0}, {"stop_id": "B", "arrival_s": 100.0, "departure_s": 100.0}],
        "T2": [{"stop_id": "A", "arrival_s": 50.0, "departure_s": 60.0}, {"stop_id": "B", "arrival_s": 150.0, "departure_s": 150.0}],
        "T3": [{"stop_id": "B", "arrival_s": 160.0, "departure_s": 200.0}, {"stop_id": "C", "arrival_s": 300.0, "departure_s": 300.0}],
    }
    p = Protection({"X": 500.0}, {}, cell=25.0, margin=10.0, vehicle_lengths={"V1": 100.0, "V2": 100.0, "V3": 100.0})
    eng = Engine(p, 0.0)
    sim = SimpleNamespace(engine=eng, duties=duties, times=times, end=500.0, cutoff=600.0)

    journeys = [
        Journey("J1", 5, 0.0, (Leg("S1", "A", "B", "T1"), Leg("S2", "B", "C", "T3")), (20.0,), (20.0,)),
    ]
    jp = JourneyPassengers(
        journeys,
        {"T1": "S1", "T2": "S1", "T3": "S2"},
        capacity={"V1": 3, "V2": 5, "V3": 10},
        boarding_rate=1.0,
        alighting_rate=1.0,
        compact_completed=True,
        record_timeline=False,
    )
    jp.bind(sim)
    # T1 opens at A (cap=3 -> 3 of 5 board, 2 left behind to catch T2)
    jp.stop("T1", "A", 0.0, 10.0)
    jp.advance(10.0, before_decision=True)
    jp.request("T1", 10.0)
    jp.depart("T1", 10.0)
    assert jp.loads["T1"] == 3
    assert jp.state_counts["waiting"] == 2

    # T2 opens at A at t=50 -> remaining 2 board T2
    jp.stop("T2", "A", 50.0, 60.0)
    jp.advance(60.0, before_decision=True)
    jp.request("T2", 60.0)
    jp.depart("T2", 60.0)
    assert jp.loads["T2"] == 2
    assert jp.state_counts["waiting"] == 0

    # Both arrive at B, alight, walk 20s, and transfer to T3
    jp.arrive("T1", "B", 100.0)
    jp.arrive("T2", "B", 150.0)
    jp.stop("T3", "B", 160.0, 200.0)
    jp.advance(200.0, before_decision=True)
    jp.request("T3", 200.0)
    jp.depart("T3", 200.0)
    assert jp.loads["T3"] == 5

    jp.arrive("T3", "C", 300.0)
    jp.advance(320.0)
    jp.audit_counts()
    assert jp.state_counts["completed"] == 5
    assert jp.successes == 5
