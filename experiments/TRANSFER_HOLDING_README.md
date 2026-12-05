# Passenger-transfer holding: baseline, Sarsa and Q-learning

Implemented on `codex/transfer-holding-td`. This is a small synthetic transfer experiment using the existing physical movement, protection, boarding and passenger engines. It is not a full L-line interchange or network congestion experiment. The frozen baseline and its files are unchanged.

## Run

Use Python 3.14 and the dependencies in `mta_stage1/requirements.lock`, as described in the root README. From the repository root:

```sh
rtk proxy .venv/bin/python -m pytest experiments/test_transfer_holding.py mta_stage1/tests -q
rtk proxy .venv/bin/python experiments/transfer_holding.py --output-dir runs/holding-trial --episodes 20 --seeds 42 --test-cases 8 --eval-every 10
rtk proxy .venv/bin/python experiments/transfer_holding.py --output-dir runs/holding-training --episodes 2000 --seeds 42 43 44 --test-cases 100 --eval-every 100
```

Each output directory must be new. The default training budget is a starting choice, not a convergence guarantee. A small trial only verifies execution.

## What the agent controls

One connecting train can DEPART or WAIT another 20 seconds, up to 120 seconds of deliberate holding. Holding keeps boarding open; departure closes it to new boarding. People already boarding finish before the train moves. All movement and physical protection still use the original engine. FollowTimetable supplies speed requests for every method. Routes and speed are not learned.

The baseline chooses DEPART at the first decision. Tests compare its movements and passenger timeline directly with the existing controller and original passenger bridge, including passengers arriving exactly at departure time. At a decision timestamp, new boarding waits for the action: WAIT permits it; DEPART does not. Boarding already underway continues in either case.

Three trains use independent approach tracks: an inbound train, the controlled connection and a later connection. The controlled train arrives at second 200 and is scheduled to depart at 240. The inbound train arrives at 170 plus a supplied delay. Passengers who miss or cannot fit on the first connection can use the later train. Every scenario runs through second 900.

## Passengers already aboard

The original onboard cohort occupies seats and accrues passenger time from the controlled train's physical arrival at the transfer station until its physical destination arrival. All these riders are assumed to exit at that destination. Their time is separate from transfer passengers, so nobody is counted twice.

`onboard_delay_person_seconds` measures time beyond the no-hold scheduled journey (including any boarding-induced departure delay). Ten riders held for 20 extra seconds incur 200 passenger-seconds. `onboard_person_seconds` includes their ordinary riding time too. If their train has not arrived by the cutoff, those riders count as unfinished.

Transfer passengers accumulate walking, waiting, boarding, riding and getting-off time through the existing engine. Their inbound ride before getting off is excluded; it is identical across controllers for the same scenario. The current fixture does not model onboard riders on the later train or indirect effects on a whole network.

## Learning

Both agents start Q values at zero, use alpha 0.5, epsilon 0.1 and gamma 1, and break ties in the order DEPART then WAIT. Only legal actions are considered. Sarsa uses the chosen next action in its update and executes that action. Q-learning uses the highest legal next-action estimate. Terminal updates use reward alone. Evaluation disables both exploration and updates.

Each reward is minus the passenger-seconds incurred since the previous decision divided by 60. This gives passenger-minutes of cost. After DEPART, the environment follows the remaining journeys through the cutoff; the entire remaining cost belongs to that final action. At cutoff, add 900 passenger-seconds per unfinished person. Time before the first decision is reported in total cost but excluded from learning rewards because the agent could not affect it. The sum of rewards equals negative `decision_cost_person_seconds / 60`.

The Q-table key contains lateness in 20-second ranges, approaching passenger count, ETA in 20-second ranges, waiting and boarding counts, free seats, train load, time until the next service in 20-second ranges, and remaining holding allowance. Remaining episode time follows from lateness because the start and cutoff are fixed. This compact state is an approximation.

**ETA assumption:** the announced inbound delay and fixed walking duration are known exactly in this first synthetic experiment. The observation computes ETA from those values; this is not a deployed passenger tracking system. An experiment with uncertain ETA would require separate estimates rather than giving the controller future random outcomes.

## Repeatable comparisons

Training scenarios vary inbound delay (0, 20, 40, 80 seconds), walking time (40, 60, 80, 100 seconds), transfer group (5 or 15), original riders (10 or 40), capacity (40 or 60), and later departure (480 or 600 seconds). Sarsa and Q-learning receive the same saved training scenarios for each seed. Fresh agents are trained for each seed. Agent exploration uses a separate random generator.

Development cases use seed 800001; final cases use 900001. These are independently sampled cases from the same distribution, not a guarantee that every parameter combination is unseen during training. Evaluate periodically on development cases; use them for choosing settings. Do not tune using the final results.

Outputs:

- `settings.json`: settings, development/test scenarios and source hashes.
- `training_cases_SEED.json`: exact training scenarios.
- `learning.csv`: periodic greedy development evaluations, including episode zero.
- `final_evaluation.csv`: one row per final case/controller/seed; baseline is run once because it is deterministic.
- `summary.json`: final averages; these are descriptive, not significance tests.
- `sarsa_SEED.json` and `q_learning_SEED.json`: learned tables and agent settings (not exact-resumption checkpoints).

Compare total passenger time, missed connections, train delay and unfinished journeys. Use per-case comparisons and variability across independent training seeds when drawing conclusions. Do not count the repeated baseline as independent training runs.

## Implementation

`transfer_holding.py` contains the environment, holding passenger bridge, agents and harness. `multi_transfer_scenario.py` supplies the existing physical fixture. The only shared-code change allows LiveTransfers subclasses to select their passenger engine class; its default behavior is unchanged. The holding wrapper uses existing internal event hooks, so its regression tests should accompany future passenger-engine changes.

## Verification in this checkout

A 20-episode trial completed for both agents with seed 42 and eight identical final cases per controller. Results are under `runs/transfer-holding-smoke-verified/`. This is an execution check, not a trained-policy conclusion. The trial used the existing simulator Python environment at `../../outputs/mta_stage1/.venv/bin/python`; the portable commands above assume you created the repository-local environment.

## Plot a completed run

```sh
rtk proxy .venv/bin/python experiments/plot_transfer_holding.py runs/transfer-holding-full
```

The plotter writes `learning_curves.png/pdf` and `final_comparison.png/pdf`. Learning curves compare greedy policies on the same development scenarios, with one standard error across training seeds. The final chart uses the separate final test scenarios and shows individual seed means as dots. The baseline is deterministic and has no training-seed error band. Development baseline results are computed using the unchanged simulator and saved as `development_baseline.json`.

## Monte Carlo comparison

The harness now includes on-policy first-visit Monte Carlo, the method used in the previous homework. It uses the same zero initial values, epsilon 0.1, gamma 1, legal actions and fixed tie-breaking. After a complete episode it calculates returns, updates each state/action pair only on its first occurrence, and averages the observed returns using 1 divided by its visit count. It does not use the TD methods' fixed alpha of 0.5. Greedy evaluation derives a policy from values learned under exploratory behavior, as with the earlier homework.

```sh
rtk proxy .venv/bin/python experiments/transfer_holding.py --output-dir runs/transfer-holding-with-mc --episodes 2000 --seeds 42 43 44 --test-cases 100 --eval-every 100
rtk proxy .venv/bin/python experiments/plot_transfer_holding.py runs/transfer-holding-with-mc
```

All methods receive the same scenario sequences and equal episode budgets. Episodes can involve different numbers of decisions. These comparisons concern the complete methods and their stated update settings, not just whether they update during or after an episode. The older three-controller results remain under `runs/transfer-holding-full/`.
