"""One-transfer holding experiment using the existing physical/passenger engines.

Synthetic independent approach tracks; not a network congestion experiment.
No modifications to the baseline engine are required.
"""
from dataclasses import dataclass, asdict
from pathlib import Path
import argparse
import csv
import json
import random
import statistics
from multi_transfer_scenario import SeveralTrains, TRAVEL
from live_passengers import LiveTransfers, IncomingTransfer, ExternalPassengers
from passengers import PassengerGroup, TrainVisit
from rail_environment import RailEnvironment
from controller_interface import FollowTimetable

DEPART, WAIT = "DEPART", "WAIT"

@dataclass(frozen=True)
class Scenario:
    inbound_delay_s: int = 0
    walk_s: int = 80
    incoming_count: int = 5
    onboard_count: int = 10
    capacity: int = 40
    next_departure_s: int = 600

    def __post_init__(self):
        if any(type(v) is not int or v < 0 for v in asdict(self).values()):
            raise ValueError("Scenario settings must be nonnegative integers")
        if self.incoming_count < 1 or self.capacity < self.onboard_count:
            raise ValueError("Invalid count or capacity")
        if self.next_departure_s <= 360 or self.next_departure_s > 700:
            raise ValueError("Later service must depart after maximum hold and before cutoff")
        if 170 + self.inbound_delay_s + self.walk_s > 750:
            raise ValueError("Transfer arrival must precede the scenario cutoff")

class DecisionPassengers(ExternalPassengers):
    """Pause new boarding at a decision timestamp until WAIT or DEPART."""
    decision_at = 240.

    def _board(self, train):
        if train.visit.trip_id == "c1" and self.now >= self.decision_at:
            return
        super()._board(train)


class HoldingTransfers(LiveTransfers):
    """Defer the controlled train's request until the action DEPART."""
    passenger_engine_class = DecisionPassengers

    def __init__(self, incoming, visits):
        super().__init__(incoming, visits)
        self.hold_until = 240.

    def stop(self, trip, stop, time, departure):
        if trip != "c1" or stop != "transfer":
            return super().stop(trip, stop, time, departure)
        from dataclasses import replace
        t = self.engine.trains[trip]
        self.opened.add(trip)
        t.visit = replace(t.visit, open_s=time)
        self.engine._schedule(time, 1, "open:" + trip, "open", trip)
        self.links.append(dict(event="physical_stop", trip_id=trip,
                               stop_id=stop, time_s=time, departure_request_s=None))

    def advance(self, time):
        super().advance(time)
        entry = self.sim.engine.pending.get("c1")
        if entry and entry[0].label == "service:c1:1":
            entry[0].earliest = max(entry[0].earliest, self.hold_until)

    def request_departure(self):
        self.engine._schedule(self.engine.now, 3, "request:c1", "request", "c1")
        self.advance(self.engine.now)

class TransferEnvironment:
    WAIT_SECONDS = 20
    MAX_HOLD = 120
    CUTOFF = 900
    UNFINISHED_COST_SECONDS = 900

    def reset(self, scenario):
        self.scenario = scenario
        self.held = 0
        self.done = False
        plan = {"in_a": (170 + scenario.inbound_delay_s, 190 + scenario.inbound_delay_s),
                "c1": (200, 240), "c2": (scenario.next_departure_s - 40, scenario.next_departure_s)}
        group = PassengerGroup("a", scenario.incoming_count, 0, scenario.walk_s,
                               "transfer", "B", "c1", "destination")
        visits = [TrainVisit("c1", "B", "transfer", 0, 240, scenario.capacity,
                             initial_occupancy=scenario.onboard_count),
                  TrainVisit("c2", "B", "transfer", 0, scenario.next_departure_s,
                             scenario.incoming_count)]
        self.rail = RailEnvironment(simulator_factory=lambda: SeveralTrains(plan, self.CUTOFF),
            passenger_factory=lambda: HoldingTransfers([IncomingTransfer("in_a", "transfer", group)], visits))
        self.rail.reset()
        self._advance_to(240)
        self.initial_cost = self._cost()
        self.last_cost = self.initial_cost
        return self.observe()

    def _advance_to(self, time):
        # Stop BEFORE dispatch at the decision boundary. Existing native event
        # ordering processes walking/boarding completions at that timestamp.
        sim = self.rail.sim
        cutoff = sim.cutoff
        sim.cutoff = time
        try:
            while sim.engine.now < time - 1e-8:
                self.rail.step(FollowTimetable().act(self.rail.decisions()))
        finally:
            sim.cutoff = cutoff

    def legal_actions(self):
        if self.done: return ()
        return (DEPART, WAIT) if self.held < self.MAX_HOLD else (DEPART,)

    def observe(self):
        if self.done: return None
        now = self.rail.sim.engine.now
        engine = self.rail.passengers.engine
        portions = list(engine.portions.values())
        approaching = sum(p.count for p in portions if p.state in ("not_started", "walking"))
        # Perfect ETA assumption for this synthetic experiment: the announced
        # inbound delay and fixed walking duration are known to the controller.
        eta = max(0, 170 + self.scenario.inbound_delay_s + self.scenario.walk_s - now) if approaching else -1
        train = engine.trains["c1"]
        waiting = sum(p.count for p in portions if p.state == "waiting")
        boarding = sum(p.count for p in portions if p.state == "boarding" and p.boarded_trip == "c1")
        return (int((now - 240)//20), approaching, int(eta//20), waiting, boarding,
                train.visit.capacity - train.load - train.reserved, train.load,
                int((self.scenario.next_departure_s-now)//20), (self.MAX_HOLD-self.held)//20)

    def _onboard_time(self):
        now = self.rail.sim.engine.now
        arrivals = [m["end_s"] for m in self.rail.sim.engine.moves
                    if m["label"] == "service:c1:1" and m["end_s"] <= now]
        # Follow the original onboard cohort from c1 arrival at the transfer
        # station to physical destination arrival. They all exit there.
        end = min(arrivals) if arrivals else now
        return self.scenario.onboard_count * max(0, end-200)

    def _unfinished(self):
        total = self.rail.passengers.engine.summary()["unfinished_passengers"]
        arrived = any(m["label"] == "service:c1:1" and m["end_s"] <= self.rail.sim.engine.now
                      for m in self.rail.sim.engine.moves)
        return total + (0 if arrived else self.scenario.onboard_count)

    def _cost(self):
        cost = sum(self.rail.passengers.engine.person_seconds.values()) + self._onboard_time()
        if self.done: cost += self.UNFINISHED_COST_SECONDS * self._unfinished()
        return cost

    def step(self, action):
        if self.done: raise RuntimeError("Reset before another action")
        if action not in self.legal_actions(): raise ValueError("Illegal action")
        bridge = self.rail.passengers
        if action == WAIT:
            self.held += self.WAIT_SECONDS
            target = self.rail.sim.engine.now + self.WAIT_SECONDS
            bridge.hold_until = target
            bridge.engine.decision_at = target
            bridge.engine._board(bridge.engine.trains["c1"])
            bridge.advance(self.rail.sim.engine.now)
            self.rail._batch = None
            self._advance_to(target)
        else:
            bridge.request_departure()
            self.rail._batch = None
            self._advance_to(self.CUTOFF)
            self.done = True
        cost = self._cost()
        reward = -(cost-self.last_cost)/60
        self.last_cost = cost
        return self.observe(), reward, self.done

    def metrics(self):
        summary = self.rail.passengers.engine.summary()
        departures = [e["time_s"] for e in self.rail.passengers.links
                      if e["event"] == "physical_departure" and e["trip_id"] == "c1"]
        delay = max(0, departures[0]-240) if departures else self.CUTOFF-240
        return dict(total_person_seconds=self._cost(),
                    decision_cost_person_seconds=self._cost()-self.initial_cost,
                    transfer_person_seconds=sum(summary["person_seconds"].values()),
                    onboard_person_seconds=self._onboard_time(),
                    onboard_delay_person_seconds=max(0, self._onboard_time()-self.scenario.onboard_count*(40+TRAVEL)),
                    train_delay_seconds=delay, deliberate_hold_seconds=self.held,
                    successful_connections=summary["successful_connections"],
                    missed_connections=summary["missed_connections"],
                    unfinished_passengers=self._unfinished())

class TDAgent:
    def __init__(self, method, alpha=0.5, epsilon=0.1, seed=0):
        if method not in ("sarsa", "q_learning"): raise ValueError("Unknown method")
        if not 0 < alpha <= 1 or not 0 <= epsilon <= 1: raise ValueError("Invalid settings")
        self.method, self.alpha, self.epsilon = method, alpha, epsilon
        self.rng = random.Random(seed)
        self.q = {}

    def choose(self, state, actions, training):
        if training and self.rng.random() < self.epsilon: return self.rng.choice(actions)
        return max(actions, key=lambda a: self.q.get((state,a), 0.))

    def update(self, state, action, reward, next_state, next_action, legal, done):
        target = reward
        if not done:
            target += (self.q.get((next_state,next_action),0.) if self.method == "sarsa"
                       else max(self.q.get((next_state,a),0.) for a in legal))
        current = self.q.get((state,action),0.)
        self.q[(state,action)] = current + self.alpha*(target-current)

    def save(self, path):
        path.write_text(json.dumps(dict(method=self.method, alpha=self.alpha, epsilon=self.epsilon,
            gamma=1, q=[dict(state=s, action=a, value=v) for (s,a),v in sorted(self.q.items())]), indent=2))


class MonteCarloAgent(TDAgent):
    """On-policy first-visit MC, sample-average returns, gamma=1."""
    def __init__(self, epsilon=0.1, seed=0):
        super().__init__("sarsa", epsilon=epsilon, seed=seed)
        self.method = "monte_carlo"
        self.counts = {}

    def learn(self, episode):
        returns = [0.] * len(episode)
        total = 0.
        for i in range(len(episode)-1, -1, -1):
            total += episode[i][2]
            returns[i] = total
        seen = set()
        for (state, action, _), value in zip(episode, returns):
            key = (state, action)
            if key in seen:
                continue
            seen.add(key)
            self.counts[key] = self.counts.get(key, 0) + 1
            current = self.q.get(key, 0.)
            self.q[key] = current + (value-current)/self.counts[key]

    def update(self, *args):
        raise RuntimeError("Monte Carlo learns only from complete episodes")

    def save(self, path):
        path.write_text(json.dumps(dict(method=self.method, epsilon=self.epsilon,
            gamma=1, update="first-visit sample average",
            q=[dict(state=s, action=a, value=v, count=self.counts[(s,a)])
               for (s,a),v in sorted(self.q.items())]), indent=2))


def run_episode(env, agent, scenario, training=False):
    state = env.reset(scenario)
    action = DEPART if agent is None else agent.choose(state, env.legal_actions(), training)
    total = 0
    episode = []
    while True:
        next_state, reward, done = env.step(action)
        total += reward
        legal = env.legal_actions()
        next_action = None if done else agent.choose(next_state, legal, training)
        if training:
            if isinstance(agent, MonteCarloAgent):
                episode.append((state, action, reward))
            else:
                agent.update(state, action, reward, next_state, next_action, legal, done)
        if done:
            if training and isinstance(agent, MonteCarloAgent):
                agent.learn(episode)
            return dict(return_value=total, **env.metrics())
        state, action = next_state, next_action


def scenarios(seed, count):
    rng = random.Random(seed)
    return [Scenario(inbound_delay_s=rng.choice([0,20,40,80]), walk_s=rng.choice([40,60,80,100]),
                     incoming_count=rng.choice([5,15]), onboard_count=rng.choice([10,40]),
                     capacity=rng.choice([40,60]), next_departure_s=rng.choice([480,600]))
            for _ in range(count)]


def write_csv(path, rows):
    with path.open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader(); writer.writerows(rows)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--episodes", type=int, default=2000)
    parser.add_argument("--seeds", type=int, nargs="+", default=[42,43,44])
    parser.add_argument("--test-cases", type=int, default=100)
    parser.add_argument("--eval-every", type=int, default=100)
    args = parser.parse_args()
    if min(args.episodes,args.test_cases,args.eval_every) < 1: parser.error("Counts must be positive")
    args.output_dir.mkdir(parents=True, exist_ok=False)
    tests = scenarios(900001, args.test_cases)
    development = scenarios(800001, 20)
    manifest = dict(episodes=args.episodes,seeds=args.seeds,test_cases=[asdict(s) for s in tests],
                    development_cases=[asdict(s) for s in development], alpha=0.5,epsilon=0.1,gamma=1,
                    monte_carlo_update="first-visit sample average (1/visit count)",
                    wait_seconds=20,max_hold_seconds=120,cutoff_seconds=900,
                    unfinished_cost_seconds=900,state_schema="see TransferEnvironment.observe",
                    scope="Synthetic physical transfer; independent tracks; known ETA; no network congestion")
    import hashlib
    root = Path(__file__).resolve().parents[1]
    sources = [Path(__file__), Path(__file__).with_name("multi_transfer_scenario.py")]
    sources += list((root/"mta_stage1/scripts").glob("*.py"))
    manifest["source_sha256"] = {str(p.relative_to(root)):hashlib.sha256(p.read_bytes()).hexdigest() for p in sources}
    (args.output_dir/"settings.json").write_text(json.dumps(manifest,indent=2))
    final, learning = [], []
    env = TransferEnvironment()
    for i, case in enumerate(tests):
        final.append(dict(method="baseline",seed=-1,case=i,**run_episode(env,None,case)))
    for seed in args.seeds:
        train = scenarios(seed, args.episodes)
        (args.output_dir/f"training_cases_{seed}.json").write_text(json.dumps([asdict(s) for s in train]))
        for method in ("sarsa", "q_learning", "monte_carlo"):
            agent = MonteCarloAgent(seed=seed) if method == "monte_carlo" else TDAgent(method, seed=seed)
            for episode in range(args.episodes+1):
                if episode:
                    run_episode(env, agent, train[episode-1], training=True)
                if episode % args.eval_every == 0 or episode == args.episodes:
                    values = [run_episode(env,agent,c) for c in development]
                    learning.append(dict(method=method,seed=seed,episode=episode,
                        **{k:statistics.mean(v[k] for v in values) for k in values[0]}))
            agent.save(args.output_dir/f"{method}_{seed}.json")
            for i, case in enumerate(tests):
                final.append(dict(method=method,seed=seed,case=i,**run_episode(env,agent,case)))
            print(f"Finished {method}, seed {seed}", flush=True)
    write_csv(args.output_dir/"learning.csv",learning)
    write_csv(args.output_dir/"final_evaluation.csv",final)
    summary = {m:{k:statistics.mean(r[k] for r in final if r["method"]==m)
                 for k in final[0] if k not in ("method","seed","case")}
               for m in ("baseline","sarsa","q_learning","monte_carlo")}
    (args.output_dir/"summary.json").write_text(json.dumps(summary,indent=2))
    print(json.dumps(summary,indent=2))

if __name__ == "__main__": main()
