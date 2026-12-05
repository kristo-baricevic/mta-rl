# Learning when to wait for a transfer

Draft for discussion. No simulator or agent code has changed.

Question: Can Sarsa learn when waiting for transferring passengers saves more passenger time than it costs?

Start with one transfer location and one connecting train whose departure we control. Other trains follow the existing timetable controller. Keep the existing movement, capacity, boarding and track protection rules. The first experiment uses synthetic passenger groups, not a claim about real MTA transfer demand.

## Comparisons

- Existing controller: depart when the existing rules permit, without an extra hold for approaching passengers.
- Sarsa: learn whether to depart or wait.
- Optional Q-learning: same information, actions and rewards, but a different estimate update.

The existing controller is a useful non-learning baseline. Adding Q-learning is a proposed additional comparison, not yet an implementation decision.

## Environment changes

Proposed starting choices: WAIT lasts 20 seconds; allow at most 120 seconds of deliberate holding. These are experiment settings, not existing operating rules.

The current VehicleAction only requests speeds. Add a separate departure-hold request rather than treating a low speed as a hold. Keep speed choices under FollowTimetable for all comparisons. Holding must prevent dispatch and keep boarding open. Choosing DEPART closes boarding to new arrivals under the existing boarding rules; boarding already underway finishes, and physical protection still decides when movement can start. Once DEPART is chosen, the agent cannot reverse it.

```
function reset(scenario):
    create fresh trains and passengers from the supplied scenario
    apply the scenario's inbound-train delay
    set deliberate_hold_seconds = 0
    run the existing controller until the selected train can request departure
    return observe(), whether the scenario has already ended

function observe():
    return a table key built from ranges of:
        connecting train's lateness
        number of transferring passengers still approaching
        estimated time until those passengers reach the platform
        number waiting at the platform
        available seats
        number of passengers already aboard
        time until the next connecting service
        remaining deliberate holding allowance
        remaining episode time

    use a distinct value when no transferring passengers are approaching
    use information available now, not the actual future arrival time
    define and save the ranges before training

function legal_actions():
    if the holding allowance is exhausted:
        return [DEPART]
    return [DEPART, WAIT]

function step(action):
    verify action is legal before changing anything
    remember passenger-time totals before advancing

    if action == WAIT:
        block the selected train's departure for 20 seconds
        keep boarding open and process all train and passenger events
        increase deliberate_hold_seconds by 20
        advance to the next departure decision, or the episode end

    if action == DEPART:
        release the deliberate hold and request departure
        finish boarding already underway and obey physical constraints
        run the rest of this scenario with the existing controller

    cost = passenger seconds accumulated since the previous decision
    reward = -cost / 60
    if the episode reaches its fixed cutoff with unfinished passengers:
        subtract a predeclared cost for each unfinished journey

    record transfers caught, missed connections, journey times and train delay
    return observe(), reward, episode_finished
```

Count each tracked passenger once per elapsed second while walking, waiting, boarding, riding or getting off. Both comparisons must track the same people through the same destinations. The current engine only uses existing onboard passengers as capacity counts; extend their time accounting so holding a train also charges time to those people. Otherwise the reward would favor waiting without accounting for those it delays.

After DEPART, continue following passengers who miss the connection onto later trains. The episode ends when the tracked journeys finish or a fixed cutoff is reached, not when the selected train leaves. Choose a cutoff long enough to include later services, report unfinished journeys, and fix the cutoff cost before comparing agents. Summed rewards must match the recorded passenger-time cost plus any cutoff cost.

The recorded state groups similar situations to keep the Q-table manageable. This is an approximation: it does not represent every detail of the simulator. For the first experiment, use a fixed route and one approaching transfer group. Report the chosen ranges and test sensitivity rather than claiming the state fully describes the network.

## Sarsa agent

Each agent has its own Q-table. Start missing entries at zero. Proposed starting settings: alpha = 0.5, gamma = 1, epsilon = 0.1. Gamma = 1 means all passenger time in this finite episode counts equally, including the longer interval after DEPART.

```
function choose_action(state, legal_actions, explore):
    if explore and random number < epsilon:
        return a random legal action
    return the legal action with the highest Q estimate
    break ties using the fixed order [DEPART, WAIT]

function update(state, action, reward, next_state, next_action, done):
    if done:
        target = reward
    else:
        target = reward + gamma * Q[next_state, next_action]
    Q[state, action] += alpha * (target - Q[state, action])

for each training episode:
    state, done = environment.reset(training_scenario)
    if done: continue
    action = choose_action(state, environment.legal_actions(), explore=true)

    while not done:
        next_state, reward, done = environment.step(action)
        next_action = NONE if done else choose_action(
            next_state, environment.legal_actions(), explore=true)
        update(state, action, reward, next_state, next_action, done)
        state = next_state
        action = next_action
```

Sarsa must execute the next action it used in its update. If we add Q-learning, its target instead uses the highest Q estimate among legal next actions. Both use reward alone at the episode end.

## Experiment harness

```
create separate training, development and final test scenarios
vary inbound delays, walking times, passenger counts and available capacity
save the scenario inputs so every controller faces the same conditions

for each independent training seed:
    initialize a fresh Sarsa agent
    train on training scenarios
    periodically evaluate without exploration or updates on development cases

evaluate the existing controller and trained agents on final test scenarios
compare passenger journey time, missed transfers, train delay and unfinished trips
plot learning progress and final comparisons across training seeds
```

Choose training limits and parameter settings using development cases, then leave the final test cases untouched until the comparison. Include cases where waiting helps, where it hurts, and where a full train cannot take the approaching passengers. Reuse scenario inputs across controllers; do not assume resetting one random seed produces matched walking times if decisions change the order of random draws.

## Checks before training

- With no deliberate hold, reproduce the existing passenger-enabled controller's results.
- A 20-second hold can let an approaching group board; DEPART prevents new boarding from starting.
- Existing boarding completion, capacity limits and track protection still apply.
- Holding adds time costs for passengers already aboard as well as transferring passengers.
- A missed connection remains in the simulation until a later ride or the cutoff.
- Passenger counts are conserved and reset starts a fresh scenario.
- On a small hand-calculated case, rewards match passenger time exactly.
- Evaluation does not change Q values, and Sarsa's chosen next action is the one executed.
