"""Unit tests for Stage 3 expanded-network RL environment wiring."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))

from expanded_passengers import ListJourneyStream
from expanded_rolling import ExpandedRolling
from journey_passengers import Journey, JourneyPassengers, Leg
from physical_core import Engine, Protection, Task
from planned_environment import PlannedEnvironment


class MiniExpandedSim:
    """Minimal single-train ExpandedRolling simulator exposing passenger_schedule()."""

    def __init__(self, cutoff=200.0):
        self.engine = Engine(Protection({'track': 4000.0}, {}), 0.0)
        self.engine.rolling = ExpandedRolling(self.engine, set(), {'V1'})
        self.start = 0.0
        self.end = cutoff
        self.cutoff = cutoff
        self.records = {}
        self.stops = []
        self.background_vehicles = set()
        self._schedule_stops = [
            dict(stop_id='S0', arrival_s=0.0, departure_s=0.0),
            dict(stop_id='S1', arrival_s=100.0, departure_s=100.0),
        ]

    def passenger_schedule(self):
        duties = {'T1': dict(instance_id='T1', vehicle_id='V1', service_epoch_utc_s=0.0)}
        trips = {'T1': list(self._schedule_stops)}
        services = {'T1': 'A'}
        return duties, trips, services

    def initialize(self):
        def program():
            self.records['T1'] = dict(vehicle_id='V1', arrival_s=None)
            yield Task(
                'service:T1:0',
                [[dict(segments=[dict(part_id='track', from_m=500.0, to_m=2500.0, length_m=2000.0, speed_cap_m_s=20.0)])]],
                0.0,
            )
            self.stops.append(dict(instance_id='T1', stop_id='S1', arrival_s=self.engine.now))
            self.records['T1']['arrival_s'] = self.engine.now

        self.engine.add('V1', program(), 'track', 500.0)


def test_expanded_rolling_responds_to_planned_speed_actions():
    """Action 1 (half speed) must slow an ExpandedRolling train relative to action 2 (full speed)."""
    env_full = PlannedEnvironment(lambda: MiniExpandedSim(120.0), reward_mode='stop', part=2)
    env_half = PlannedEnvironment(lambda: MiniExpandedSim(120.0), reward_mode='stop', part=2)
    env_full.reset()
    env_half.reset()

    # Step 1: depart at full speed vs half speed
    env_full.step({'V1': 2})
    env_half.step({'V1': 1})
    # Step 2: continue for another 20s while rolling
    env_full.step({'V1': 2})
    env_half.step({'V1': 1})

    x_full = env_full.sim.engine.rolling.states['V1']['x']
    x_half = env_half.sim.engine.rolling.states['V1']['x']
    assert env_full.sim.engine.rolling.states['V1']['fraction'] == 1.0
    assert env_half.sim.engine.rolling.states['V1']['fraction'] == 0.5
    assert x_full > x_half + 100.0

    # Action 0 while moving must command fraction 0.0 and brake to a stop
    env_full.step({'V1': 0})
    assert env_full.sim.engine.rolling.states['V1']['fraction'] == 0.0
    assert env_full.sim.engine.rolling.states['V1']['speed'] == 0.0


def test_list_journey_stream_cap_end_preserves_conservation():
    """Capping an arrival stream excludes future arrivals cleanly without violating conservation."""
    leg = Leg(service='A', origin='S0', destination='S1', intended_trip='T1')
    journeys = [
        Journey('J1', 10, 10.0, (leg,)),
        Journey('J2', 15, 50.0, (leg,)),
        Journey('J3', 20, 150.0, (leg,)),
    ]
    stream = ListJourneyStream(journeys)
    sim = MiniExpandedSim(cutoff=100.0)
    sim.end = 100.0
    pax = JourneyPassengers(
        (),
        {'T1': 'A'},
        capacity={'V1': 100},
        boarding_rate={'V1': 5.0},
        alighting_rate={'V1': 5.0},
        arrival_stream=stream,
    )
    pax.bind(sim)
    sim.initialize()

    removed = stream.cap_end(100.0)
    assert removed == 20
    pax.state_counts['not_started'] -= removed
    pax.scored_counts['not_started'] -= removed
    pax.begin_scoring(0.0)
    pax.audit_counts()

    assert stream.total_passengers == 25
    assert stream.count_from(0.0) == 25
    assert pax.summary()['requested_passengers'] == 25


def test_begin_scoring_resets_archived_scored_completed_count():
    """Mid-day begin_scoring() with compact_completed=True must pass audit_counts()."""
    leg = Leg(service='A', origin='S0', destination='S1', intended_trip='T1')
    journeys = [
        Journey('J1', 10, 0.0, (leg,)),
        Journey('J2', 15, 50.0, (leg,)),
    ]
    stream = ListJourneyStream(journeys)
    sim = MiniExpandedSim(cutoff=200.0)
    pax = JourneyPassengers(
        (),
        {'T1': 'A'},
        capacity={'V1': 100},
        boarding_rate={'V1': 10.0},
        alighting_rate={'V1': 10.0},
        arrival_stream=stream,
        compact_completed=True,
    )
    pax.bind(sim)
    sim.initialize()
    # Simulate an already-archived passenger before mid-day begin_scoring
    pax._archived_completed_count = 10
    pax._archived_scored_completed_count = 10
    pax.state_counts['completed'] = 10
    pax.scored_counts['completed'] = 10
    pax.begin_scoring(0.0)
    assert pax._archived_scored_completed_count == 0
    pax.audit_counts()

