import sys
from pathlib import Path
import pytest
sys.path.insert(0, str(Path(__file__).parent))
from transfer_holding import Scenario, TransferEnvironment, TDAgent, run_episode


def finish(env, wait=False):
    state = env.reset(Scenario(walk_s=80, incoming_count=5, onboard_count=10))
    total = 0
    if wait:
        state, reward, done = env.step("WAIT")
        total += reward
        assert not done
    state, reward, done = env.step("DEPART")
    return total + reward, env.metrics()


def test_hold_saves_connection_and_charges_existing_riders():
    base = TransferEnvironment()
    _, a = finish(base)
    held = TransferEnvironment()
    reward, b = finish(held, True)
    assert a["missed_connections"] == 5
    assert b["missed_connections"] == 0
    assert b["onboard_delay_person_seconds"] == pytest.approx(200)  # 10 existing riders * 20 seconds
    assert b["unfinished_passengers"] == 0
    assert reward == pytest.approx(-b["decision_cost_person_seconds"] / 60)
    assert held.rail.sim.engine.audit()["occupancy_errors"] == []


def test_full_train_and_hold_limit():
    env = TransferEnvironment()
    env.reset(Scenario(capacity=10, onboard_count=10))
    for _ in range(6):
        _, _, done = env.step("WAIT")
        assert not done
    assert env.legal_actions() == ("DEPART",)
    with pytest.raises(ValueError): env.step("WAIT")
    _, _, done = env.step("DEPART")
    assert done
    assert env.metrics()["missed_connections"] == 5
    with pytest.raises(RuntimeError): env.step("DEPART")


def test_reset_repeats_and_evaluation_does_not_learn():
    env = TransferEnvironment()
    assert finish(env) == finish(env)
    agent = TDAgent("sarsa", seed=4)
    before = dict(agent.q)
    run_episode(env, agent, Scenario(), training=False)
    assert agent.q == before


def test_td_targets_and_terminal():
    for method, expected in [("sarsa", 2), ("q_learning", 4)]:
        agent = TDAgent(method, alpha=0.5)
        agent.q[("next", "DEPART")] = 10
        agent.q[("next", "WAIT")] = 6
        agent.update("s", "WAIT", -2, "next", "WAIT", ("DEPART", "WAIT"), False)
        assert agent.q[("s", "WAIT")] == expected
        agent.update("terminal", "DEPART", -4, None, None, (), True)
        assert agent.q[("terminal", "DEPART")] == -2


@pytest.mark.parametrize("walk", [40, 70, 80, 100])
def test_no_hold_matches_original_controller_and_passenger_engine(walk):
    from transfer_holding import HoldingTransfers, LiveTransfers
    env = TransferEnvironment()
    env.reset(Scenario(walk_s=walk))
    env.step("DEPART")
    original = env.rail.__class__(simulator_factory=env.rail.factory,
        passenger_factory=lambda: LiveTransfers(env.rail.passengers.incoming, env.rail.passengers.visits))
    from controller_interface import FollowTimetable
    original.reset()
    original.run(FollowTimetable())
    assert original.sim.engine.moves == env.rail.sim.engine.moves
    assert original.passengers.engine.summary() == env.rail.passengers.engine.summary()
    assert original.passengers.engine.timeline == env.rail.passengers.engine.timeline


def test_exact_boundary_does_not_allow_new_boarding_after_request():
    env = TransferEnvironment()
    env.reset(Scenario(walk_s=70))  # Platform arrival is exactly departure time 240.
    env.step("DEPART")
    assert env.metrics()["successful_connections"] == 0
    assert env.metrics()["train_delay_seconds"] == pytest.approx(0)
    waiting = TransferEnvironment()
    waiting.reset(Scenario(walk_s=70))
    waiting.step("WAIT")
    waiting.step("DEPART")
    assert waiting.metrics()["successful_connections"] == 5


def test_full_train_holding_only_adds_cost():
    case = Scenario(capacity=10,onboard_count=10)
    a = TransferEnvironment(); a.reset(case); a.step("DEPART")
    b = TransferEnvironment(); b.reset(case); b.step("WAIT"); b.step("DEPART")
    assert b.metrics()["total_person_seconds"]-a.metrics()["total_person_seconds"] == pytest.approx(200)


def test_hold_remains_open_until_committed_boarding_finishes():
    env = TransferEnvironment()
    env.reset(Scenario(walk_s=88))  # Walking ends 258, boarding ends 263.
    env.step("WAIT")
    env.step("DEPART")
    assert env.metrics()["train_delay_seconds"] == pytest.approx(23)
    assert env.metrics()["onboard_delay_person_seconds"] == pytest.approx(230)


def test_q_learning_uses_only_legal_actions():
    agent = TDAgent("q_learning", alpha=1)
    agent.q[("next", "WAIT")] = 100
    agent.q[("next", "DEPART")] = -10
    agent.update("s", "WAIT", -1, "next", "DEPART", ("DEPART",), False)
    assert agent.q[("s", "WAIT")] == -11


def test_cutoff_charges_unfinished_passengers_and_balances_rewards():
    env = TransferEnvironment()
    state = env.reset(Scenario(incoming_count=1000,capacity=1010,walk_s=40))
    _, reward, done = env.step("DEPART")
    assert done
    assert env.metrics()["unfinished_passengers"] == 1010
    assert reward == pytest.approx(-env.metrics()["decision_cost_person_seconds"]/60)
    assert env.metrics()["total_person_seconds"] >= 1010*env.UNFINISHED_COST_SECONDS


def test_monte_carlo_first_visit_and_average():
    from transfer_holding import MonteCarloAgent
    agent = MonteCarloAgent()
    agent.learn([("s", "WAIT", -1), ("s", "WAIT", -2), ("t", "DEPART", -3)])
    assert agent.q[("s", "WAIT")] == -6
    assert agent.counts[("s", "WAIT")] == 1
    assert agent.q[("t", "DEPART")] == -3
    agent.learn([("s", "WAIT", -4)])
    assert agent.q[("s", "WAIT")] == -5
    assert agent.counts[("s", "WAIT")] == 2


def test_monte_carlo_episode_and_read_only_evaluation():
    from transfer_holding import MonteCarloAgent
    agent = MonteCarloAgent(seed=42)
    env = TransferEnvironment()
    result = run_episode(env, agent, Scenario(), training=True)
    assert len(agent.q) > 0
    assert sum(agent.counts.values()) > 0
    before = (dict(agent.q), dict(agent.counts), agent.rng.getstate())
    run_episode(env, agent, Scenario(), training=False)
    assert (agent.q, agent.counts, agent.rng.getstate()) == before
