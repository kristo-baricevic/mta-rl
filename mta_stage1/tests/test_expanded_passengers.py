"""Tests for expanded-network passenger streaming, profiles, and simulator integration."""
import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))

from controller_interface import FollowTimetable
from expanded_passengers import (
    ListJourneyStream,
    ParquetJourneyStream,
    build_sorted_stream,
    expanded_passenger_factory,
    vehicle_passenger_profiles,
)
from journey_passengers import Journey, JourneyPassengers, Leg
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


def _two_service_sim():
    class TwoServiceSim:
        def __init__(self):
            self.cutoff = 400.0
            self.end = 350.0
            self.engine = Engine(Protection({'L': 5000.0, 'G': 5000.0}, {}), 0.0, rolling_parts={'L', 'G'})
            self.records = {}
            self.stops = []
            self.passenger_bridge = None
            self.duties = {
                'VL': [{'instance_id': 'tL', 'source_trip_id': 'tL', 'service_epoch_utc_s': 0.0}],
                'VG': [{'instance_id': 'tG', 'source_trip_id': 'tG', 'service_epoch_utc_s': 0.0}],
            }
            self.times = {
                'tL': [
                    {'stop_id': 'L0', 'arrival_s': 10.0, 'departure_s': 10.0},
                    {'stop_id': 'L1', 'arrival_s': 90.0, 'departure_s': 100.0},
                    {'stop_id': 'L2', 'arrival_s': 180.0, 'departure_s': 180.0},
                ],
                'tG': [
                    {'stop_id': 'G0', 'arrival_s': 50.0, 'departure_s': 50.0},
                    {'stop_id': 'G1', 'arrival_s': 130.0, 'departure_s': 140.0},
                    {'stop_id': 'G2', 'arrival_s': 220.0, 'departure_s': 220.0},
                ],
            }

        def passenger_schedule(self):
            duties = {
                'tL': {'instance_id': 'tL', 'vehicle_id': 'VL', 'service_epoch_utc_s': 0.0},
                'tG': {'instance_id': 'tG', 'vehicle_id': 'VG', 'service_epoch_utc_s': 0.0},
            }
            return duties, self.times, {'tL': 'L', 'tG': 'G'}

        def initialize(self):
            def prog(v, tid, part):
                rows = self.times[tid]
                self.records[tid] = {'vehicle_id': v, 'arrival_s': None}
                ready = 0.0
                for i in range(2):
                    dep = max(ready, rows[i]['departure_s'])
                    if self.passenger_bridge:
                        self.passenger_bridge.stop(tid, rows[i]['stop_id'], self.engine.now, dep)
                    yield Task(
                        f'service:{tid}:{i}',
                        [[{'segments': [_seg(part, 500.0 + 1000.0 * i, 1500.0 + 1000.0 * i)]}]],
                        dep,
                        rows[i + 1]['arrival_s'],
                    )
                    self.stops.append({'instance_id': tid, 'stop_id': rows[i + 1]['stop_id'], 'arrival_s': self.engine.now})
                    if self.passenger_bridge:
                        self.passenger_bridge.arrive(tid, rows[i + 1]['stop_id'], self.engine.now)
                    ready = self.engine.now + 10.0
                self.records[tid]['arrival_s'] = self.engine.now

            self.engine.add('VL', prog('VL', 'tL', 'L'), 'L', 500.0)
            self.engine.add('VG', prog('VG', 'tG', 'G'), 'G', 500.0)

        def save_results(self, out):
            return {'completed': len(self.records)}

    return TwoServiceSim


def test_streaming_and_compaction_match_in_memory_exact():
    """Streaming arrivals + compact_completed produces identical results to in-memory mode."""
    journeys = [
        Journey('g1', 3, 2.0, (Leg('L', 'L0', 'L1', 'tL'), Leg('G', 'G1', 'G2', 'tG')), (15.0,), (15.0,)),
        Journey('g2', 5, 5.0, (Leg('L', 'L0', 'L2', 'tL'),)),
        Journey('g3', 4, 40.0, (Leg('G', 'G0', 'G2', 'tG'),)),
    ]
    sim_cls = _two_service_sim()

    def run_mode(streaming):
        def factory(sim):
            if streaming:
                return JourneyPassengers(
                    (),
                    {'tL': 'L', 'tG': 'G'},
                    capacity={'VL': 6, 'VG': 10},
                    boarding_rate={'VL': 1.0, 'VG': 2.0},
                    alighting_rate={'VL': 2.0, 'VG': 2.0},
                    arrival_stream=ListJourneyStream(journeys),
                    compact_completed=True,
                    record_timeline=False,
                )
            return JourneyPassengers(
                journeys,
                {'tL': 'L', 'tG': 'G'},
                capacity={'VL': 6, 'VG': 10},
                boarding_rate={'VL': 1.0, 'VG': 2.0},
                alighting_rate={'VL': 2.0, 'VG': 2.0},
            )

        env = RailEnvironment(simulator_factory=sim_cls, passenger_factory=factory)
        env.run(FollowTimetable())
        env.passengers.audit_counts()
        return env.passengers.summary(), env.sim.stops, len(env.passengers.portions)

    mem_sum, mem_stops, _ = run_mode(False)
    str_sum, str_stops, active_portions = run_mode(True)

    assert str_sum == mem_sum
    assert str_stops == mem_stops
    # Capacity 6 on VL splits g2 (3 from g1 + 3 from g2 board; 2 left behind).
    assert str_sum['requested_passengers'] == 12
    assert str_sum['completed_passengers'] == 10
    assert str_sum['unfinished_passengers'] == 2
    assert str_sum['successful_connections'] == 3
    # Compaction removed all 10 completed passengers from active memory, retaining only the 2 waiting.
    assert active_portions == 1


def test_rail_environment_journey_passengers_holds_for_boarding_and_exports(tmp_path):
    """Committed boarding delays train departure; RailEnvironment.export writes audited passengers.json."""
    # 5 people at 1 pax/s starting at t=8 -> committed boarding finishes at t=13 (past scheduled dep t=10).
    journeys = [
        Journey('slow_group', 5, 8.0, (Leg('L', 'L0', 'L1', 'tL'),)),
        Journey('late_group', 2, 11.0, (Leg('L', 'L0', 'L1', 'tL'),)),
    ]
    sim_cls = _two_service_sim()

    def factory(sim):
        return JourneyPassengers(
            journeys,
            {'tL': 'L', 'tG': 'G'},
            capacity={'VL': 10, 'VG': 10},
            boarding_rate={'VL': 1.0, 'VG': 1.0},
            alighting_rate={'VL': 2.0, 'VG': 2.0},
        )

    env = RailEnvironment(simulator_factory=sim_cls, passenger_factory=factory)
    env.run(FollowTimetable())
    out = tmp_path / 'out'
    out.mkdir()
    env.passengers.export(out / 'passengers.json')
    exported = json.loads((out / 'passengers.json').read_text())

    # VL departed at t=13 (held 3s for slow_group, did not accept late_group arriving after t=10 request).
    l_moves = [m for m in env.sim.engine.moves if m['label'] == 'service:tL:0']
    assert len(l_moves) == 1
    assert l_moves[0]['motion_start_s'] == pytest.approx(13.0)
    assert exported['completed_passengers'] == 5
    assert exported['unfinished_passengers'] == 2


def test_parquet_stream_builder_ignores_excluded_files_and_sorts_chronologically(tmp_path):
    """build_sorted_stream honors manifest.json, skips excluded files, and streams in exact arrival order."""
    demand = tmp_path / 'demand'
    demand.mkdir()

    def write_p(name, rows):
        pq.write_table(pa.Table.from_pylist(rows), demand / name)

    leg_a = [{'service': 'L', 'origin': 'L0', 'destination': 'L1', 'intended_trip': 'tL'}]
    write_p('destination-0.parquet', [
        {'id': 'p_late', 'count': 1, 'arrival_s': 7205.0, 'legs': leg_a, 'walking_s': [], 'walking_estimate_s': []},
        {'id': 'p_early', 'count': 2, 'arrival_s': 100.0, 'legs': leg_a, 'walking_s': [], 'walking_estimate_s': []},
    ])
    write_p('destination-1.parquet', [
        {'id': 'p_mid', 'count': 1, 'arrival_s': 50.0, 'legs': leg_a, 'walking_s': [], 'walking_estimate_s': []},
    ])
    # Trap excluded file that must NOT be ingested.
    write_p('excluded-0.parquet', [
        {'id': 'p_excluded', 'count': 99, 'arrival_s': 10.0, 'legs': leg_a, 'walking_s': [], 'walking_estimate_s': []},
    ])
    (demand / 'manifest.json').write_text(json.dumps({
        'ready': True,
        'selection_rule': 'test_rule',
        'requested_passengers': 4,
        'unassigned_passengers': 0,
        'destinations': [
            {'destination': '0', 'passengers': 3, 'file': 'destination-0.parquet'},
            {'destination': '1', 'passengers': 1, 'file': 'destination-1.parquet'},
        ],
    }))

    stream_dir = tmp_path / 'stream'
    mf = build_sorted_stream(demand, stream_dir)
    assert mf['total_passengers'] == 4
    assert len(mf['partitions']) == 2

    # Full stream order
    full = ParquetJourneyStream(stream_dir)
    assert full.total_passengers == 4
    seen = []
    while full.peek_time() is not None:
        g = full.pop_next()
        seen.append((g.id, g.count, g.arrival_s))
    assert seen == [('p_mid', 1, 50.0), ('p_early', 2, 100.0), ('p_late', 1, 7205.0)]
    assert full.count_from(100.0) == 3
    assert full.count_from(101.0) == 1

    # Windowed slice [60, 7200) includes only p_early
    sliced = ParquetJourneyStream(stream_dir, start_s=60.0, end_s=7200.0)
    assert sliced.total_passengers == 2
    assert sliced.pop_next().id == 'p_early'
    assert sliced.peek_time() is None


def test_streaming_begin_scoring_separates_warmup_and_scored_cohorts():
    """Warm-up passengers remain physical while begin_scoring isolates post-warmup metrics."""
    journeys = [
        Journey('warmup', 4, 2.0, (Leg('L', 'L0', 'L1', 'tL'),)),
        Journey('scored', 2, 45.0, (Leg('G', 'G0', 'G2', 'tG'),)),
    ]
    sim_cls = _two_service_sim()

    sim = sim_cls()
    bridge = JourneyPassengers(
        (),
        {'tL': 'L', 'tG': 'G'},
        capacity={'VL': 10, 'VG': 10},
        boarding_rate={'VL': 2.0, 'VG': 2.0},
        alighting_rate={'VL': 2.0, 'VG': 2.0},
        arrival_stream=ListJourneyStream(journeys),
        compact_completed=True,
    )
    bridge.bind(sim)
    sim.initialize()
    bridge.advance(20.0)
    bridge.begin_scoring(20.0)
    bridge.audit_counts()
    assert bridge.summary()['requested_passengers'] == 2
    assert bridge.state_counts['onboard'] == 4  # warmup riders already physically onboard VL
    assert bridge.onboard('VL') == 4


def test_vehicle_passenger_profiles_and_partial_platform():
    """All five vehicle classes and partial-platform 302 145 St map to approved settings."""
    fake_sim = SimpleNamespace(
        base=SimpleNamespace(initial={'L01': {}}),
        initial={
            'V1': {'vehicle_class': 'A_10'},
            'V2': {'vehicle_class': 'B_10'},
            'V3': {'vehicle_class': 'B_8'},
            'V4': {'vehicle_class': 'B_5'},
        },
    )
    cap, br, ar, prf = vehicle_passenger_profiles(fake_sim)
    assert cap == {'L01': 1200, 'V1': 1100, 'V2': 1450, 'V3': 1160, 'V4': 725}
    assert br == {'L01': 12.0, 'V1': 15.0, 'V2': 15.0, 'V3': 12.0, 'V4': 7.5}
    assert ar == {'L01': 16.0, 'V1': 20.0, 'V2': 20.0, 'V3': 16.0, 'V4': 10.0}
    assert prf[('3', '302N')] == pytest.approx(0.5)
    assert prf[('3', '302S')] == pytest.approx(0.5)
