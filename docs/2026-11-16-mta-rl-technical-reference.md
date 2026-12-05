# MTA RL implementation — shared technical reference

Read this alongside the [six-stage implementation plan](2026-11-16-mta-rl-implementation.md). The plan is the work sequence; this document defines the common rules and interfaces used by its tasks. Proposed values remain proposed, not verified MTA settings.

**December 3 passenger selection:** Match demand to the same 19 services using
the [fixed nominal two-hour journey rule](2026-12-03-passenger-demand-scope.md).
Keep excluded source records separate; do not count overnight waits as valid
input journeys. Once selected, passengers remain counted regardless of actual
delays, full trains or unfinished journeys. Earlier all-source-demand blocking
language is superseded by this rule; malformed inputs still block validation.

## What is ready, and what must be built

The repository at `/Users/kristo/Repos/MTA_RL` is a research archive. On 16 November 2026 its read-only verifier passed: 289 listed files, 77,172,647 bytes, no changed files or additions. That establishes archive integrity, not simulator validity.

| Available now | Required implementation work |
|---|---|
| Official 2026 systemwide track geometry and extracted L-line geometry | Validate which track sections connect and which movements are allowed |
| Full saved regular and supplemented GTFS timetable ZIPs | Build dated service trips, assign a finite fleet, map stops to physical platforms |
| `transfers.txt` with minimum transfer times | Model platform walking links and uncertainty; these values are not measurements of individual walks |
| Papers and algorithm descriptions | Implement and verify the simulator, observations, rewards, replay, learner, and evaluation |
| Bounded incident/reliability samples and source descriptions | Choose a complete calibration extract or explicitly synthetic event rates |

The saved regular feed has **no `block_id` in `trips.txt` and no `pathways.txt`**. Do not assume it gives vehicle assignments or measured walking paths. Its advertised service range is 2026-11-01 through 2027-05-15; each date still requires calendar and exception checks. Preserve the original archive and its manifests. New outputs belong outside its frozen files.


## Global constraints and design choices

- Fixed service routes; actions are `STOP_OR_HOLD`, `HALF_SPEED`, and `PERMITTED_SPEED`. A speed action means a target, not instantaneous motion. There is no route-selection action.
- Prescribed terminal and empty repositioning movements may change physical tracks where validated. Passengers and train routes are separate graphs.
- No early departures, minimum time for boarding/exiting, braking limits, resource reservations, and rear-of-train clearance apply to every method.
- Use metres, seconds, metres/second, and integer passenger counts internally. Retain original source units and identifiers in the input manifest.
- Policy decisions occur every 20 seconds. Use motion steps no larger than one second, shortened at events and track/stop boundaries. Compare against 0.5 and 0.25 seconds in development.
- A model sees current permitted information and schedules, not hidden incident end times or future random events. Protection can use hidden physical state but only returns allowed feedback, such as a blocked movement.
- Part 1 uses individual stop-completion rewards. Part 2 compares different rewards while holding simulator, observations, action choices, episode boundaries, and training allowance fixed.
- No simulator claim of real CBTC implementation or operational safety. Exact protection, speed, stopping, vehicle, and walking parameters require source evidence or labeled assumptions.
- Preserve the MTA archive. New code goes under `src/mta_rl/`; data derivatives under `data/derived/`; run results under `runs/`. Paths below are relative to `/Users/kristo/Repos/MTA_RL` unless stated otherwise.
- Build only the necessary Python tools and static plots. No web dashboard, live feed collector, routing optimizer, or comparison of event-generation algorithms in the first implementation.


## Files and interfaces

Create this layout during implementation, not while reviewing the plan:

```text
pyproject.toml, requirements.lock
src/mta_rl/
  cli.py, config.py, records.py
  data/{geometry,schedules,transfers,manifest}.py
  sim/{engine,motion,protection,fleet,passengers,disruptions}.py
  env/{environment,observations,rewards}.py
  control/{depart,timetable,transfer_rule}.py
  learning/{model,returns,replay,learner,workers,checkpoint}.py
  evaluation/{runner,metrics,report}.py
configs/{smoke,l_nominal,l_disrupted,expanded_baseline,expanded_nominal,expanded_stop,expanded_transfer}.toml
data/derived/{l,expanded}/
tests/{data,sim,env,learning,evaluation}/
tests/fixtures/{single_train,two_trains,two_services}/
runs/<run_id>/{manifest.json,metrics.parquet,events.parquet,checkpoint/}
```

`records.py` defines immutable input records and serializable state records. Do not mix GIS geometries or Python passenger objects into model tensors.

| Record | Required fields and meaning |
|---|---|
| `TrackSection` | Stable ID, start/end node, length_m, speed_limit_mps, conflict_resource_ids, provenance/assumption ID |
| `Platform` | ID, directional stop IDs, section/offset, permitted train length, passenger queue IDs |
| `ServiceTrip` | `(service_date, source_trip_id)`, service, ordered platform visits, arrival/departure seconds, prescribed physical path, assigned vehicle ID |
| `VehicleState` | Permanent ID, current trip, path position, speed, length, capacity, occupied/reserved resources, onboard counts, next assignment |
| `PassengerGroup` | ID, integer count, original arrival time, fixed platform/service itinerary, planned onward trip per transfer, walking seconds, current state |
| `Disruption` | ID, category, resource/vehicle, physical onset, announcement time, planned simulated clearance, status; future fields inaccessible to observations |
| `Scenario` | Input hashes, starting state, time window, requested trips, passenger groups, separate random-stream keys, configuration |
| `DecisionBatch` | Ordered agent IDs, float32 observation matrix, Boolean action masks; same simulation timestamp for all |
| `StepBatch` | Next decision batch, reward per input agent, true-terminal flags, collection-cutoff flags, elapsed seconds, emitted metric events |
| `ReplayItem` | Agent/episode ID, observation/action, discounted reward sum, bootstrap discount, next observation/mask, terminal flag, model version, slot generation |

Public calls:

```python
build_inputs(config: DataConfig) -> InputBundle
build_scenario(inputs: InputBundle, config: ScenarioConfig, seed: int) -> Scenario
RailEnvironment.reset(scenario: Scenario) -> DecisionBatch
RailEnvironment.step(actions: dict[str, int]) -> StepBatch
RailEnvironment.snapshot() -> Snapshot
RailEnvironment.restore(snapshot: Snapshot) -> DecisionBatch
ControlMethod.act(batch: DecisionBatch) -> dict[str, int]
Replay.add(items: list[ReplayItem]) -> None
Replay.sample(batch_size: int) -> ReplayBatch
Learner.update(batch: ReplayBatch) -> UpdateResult
run_evaluation(manifest: EvaluationManifest) -> RunIndex
```

Define the listed configuration types in `config.py` and remaining records in `records.py`. `InputBundle` contains the track graph, platform map, dated trips, transfer links, and manifests. `Snapshot` contains all mutable simulator state, queued events, clocks, random-generator states, and accumulated counters. `ReplayBatch` contains items, sampling probabilities, slot IDs/generations, and weights. `UpdateResult` contains loss, new priorities, and learner update count. `RunIndex` lists completed, failed, and incomplete run IDs and artifact paths.


## Simulator rules that must be decided before training

### Movement, stops, and fairness

Split tracks into configurable resource sections. Crossing geometry does not connect tracks automatically. Start with conservative exclusive occupation of sections and lock conflicting movements; do not claim real moving-block protection. Before entering a section, reserve enough downstream space to stop within the modeled braking distance plus the configured margin. A rejected movement brakes safely; it does not teleport back after overlap.

Resolve requests from one pre-action snapshot, using first pending request then a rotating deterministic tie-break. Keep request age until served or withdrawn. Record protection blocks separately from model decisions. Do not prioritize late trains inside protection, which would hide dispatch intelligence in the simulator.

At stations, alight first, then board from a stable arrival-order queue. Door closing and leaving cannot happen before required boarding time and scheduled departure. Once boarding begins for a stop, each boarded/alighted count is processed once. Complete the stop reward only after the required stop and minimum time are satisfied. Do not issue a second reward for the same final stop.

Represent boarding/alighting as timed service, not an instantaneous swap. Vehicle configuration supplies positive persons/second rates and minimum stop seconds. Schedule completion of the next whole passenger or group portion; passengers waiting beyond available capacity remain in the platform queue. Alighting precedes boarding, boarding cannot complete after doors close, and a positive departure request waits for committed boarding to finish. A pending hold can accept later arrivals. Test the continuous arrival case so repeated boarding cannot extend a requested departure without bound: on departure request, stop accepting new boarding work after the already-committed batch and close once it finishes and all mandatory constraints hold.

Define platform clearance and terminal turnaround paths explicitly; the rear must clear the old resource before it becomes free. Every physical vehicle has a permanent ID. If the assigned vehicle is late or disabled, the next trip waits; no automatic extra vehicles.

### Timetables and vehicle assignments

Parse the saved regular feed first. Expand `calendar.txt` with `calendar_dates.txt`; retain stop sequence, direction, calendar date, and source trip ID. Interpret times after 24:00 as part of the correct service day. Use the GTFS service-day time definition, not naive timezone midnight plus wall-clock text; test daylight-saving changes explicitly. The [GTFS reference](https://gtfs.org/documentation/schedule/reference/) supplies calendar, time, and transfer semantics.

Generate a proposed fleet assignment because the saved feed lacks vehicle blocks. At each scheduled trip start, assign the earliest available compatible vehicle at that terminal after the configured preparation time; otherwise allocate another vehicle during **offline assignment only**. Record the resulting fixed fleet size and reuse order. Reject assignments requiring impossible repositioning. This gives a minimum under the chosen assignment rule, not MTA's real roster. Freeze the assignment for all methods. Initial vehicles must fit actual modeled storage/terminal capacity; otherwise the nominal plan is not feasible.

A baseline must complete a declared nominal schedule within the modeled physical limits before learning comparisons. Do not silently lower passenger counts, delete trips, or relax protection until RL wins. An infeasible nominal schedule blocks that configuration; a disruption that makes trips impossible is a valid test outcome.

### Passengers and transfers

Represent identical passengers in counted groups to limit memory. Split groups exactly when only some fit a train. Never drop waiting groups to control memory. IDs for original passengers/group portions remain traceable across splits.

Build a directed walking graph between platform queues. Expand station-level GTFS transfers into validated directional platform links. A blanket minimum transfer time is an initial assumption, not a measured walking distribution. Explicitly include the Livonia–Junius out-of-system transfer. No walking link can move a train.

Create passenger arrivals and itineraries before a paired test. For each group, fix services/platforms and the scheduled onward trip it intends to catch. The route must be feasible under the nominal timetable and base walk. A missed intended train leads to the next eligible train on the same service pattern; a passenger cannot board a train skipping its required stop. No adaptive rerouting initially. No future passenger arrivals are visible to a model.

A successful connection means boarding the intended onward trip after completing the previous leg and walk. Count it once; late trips, capacity denial, and canceled intended trips can cause misses. Deliberately holding the arriving train to make a later departure look like the original target cannot redefine the intended trip.

The empirical base uses the saved October 2026 origin/destination averages. On December 3 the user approved multiple transfers within the same 19 services. Select the earliest scheduled arrival, breaking ties by fewer transfers and then service/trip identifiers; keep intended journeys fixed across comparisons. See `2026-12-03-passenger-route-choice-decision.md`. Capacity-scaled synthetic flows (20%, 50%, 80% of nominal seats at origin) remain optional stress settings, not estimated NYC demand. Do not infer routes or transfer share from station entrance totals, and do not reduce generated demand to fit available seats.

Walking and train-boarding parameters live in one assumptions file, with low/base/high alternatives. Trains already holding continue boarding as new passengers arrive, up to capacity. Bound intentional extra holding at a station by a proposed 120 seconds, available to every method, and test 60/180-second alternatives during development. Mandatory blockage time is not an intentional-holding violation.

### Event ordering and disruptions

Use one priority queue ordered by `(timestamp, phase, stable_id)`. At a timestamp: apply physical failures/restrictions and releases; advance valid arrivals and alighting; deliver announcements and completed passenger walks; obtain policy decisions if due; board; close doors and resolve departure reservations. Process all same-time events in each phase before moving to the next. An incident cannot occur retroactively inside a completed motion step; shorten movement to the next event boundary.

Start with direct Poisson counts per fixed-rate interval and uniform event times inside the interval. Assign resource IDs using normalized weights so a line-level rate is not multiplied by the number of track sections. Derive rates from a documented complete extract or explicitly choose synthetic rates. Keep infrastructure events separate from mileage-related breakdowns and planned work. Do not inject delayed-train counts as additional failures.

For mechanical failures accumulate `hazard += rate_per_car_mile * cars * distance_miles`; fail on crossing a unit-exponential threshold sampled for `(vehicle_id, failure_index)`. Find the crossing inside the motion step, stop safely under the declared temporary immobilization model, and renew after return. No mileage accumulates while stationary. This is an assumed failure model, not proof MDBF identifies train-disabling failures. Proposed outage durations are 2/10/30 minutes plus a controlled 120-minute blocked-track test. Obstacles prevent safe entry; they never create a retroactive collision. Overlapping restrictions clear only when all causes clear.

During a commanded breakdown stop, continue normal braking integration and occupied-resource protection until speed reaches zero. Define the temporary-unavailability timer from that stopped instant and log both threshold-crossing and stopped times. Do not set a moving train's speed or position discontinuously to zero. Opposing/following vehicles remain protected throughout.


## Learning decisions

### Observations and actions

Use one fixed-size observation schema within each comparison. Include own speed, delay, remaining stop count, distance to next required stop, current onboard load (Part 2), assigned service/terminal state, and whether holding is permitted. Encode a depth-three local track tree with padding and validity flags, plus the eight nearest relevant trains in deterministic distance/ID order. Include distance, speed, route relation, occupancy, and only announced restrictions. Disconnected paths do not imply permission to change route.

For Part 2 add, for each of the next three planned transfer stops, eight connecting-service slots: current waiting count, modeled in-transit transfer count already observable, current connecting-train delay, capacity estimate, and validity flags. A fixed manifest defines truncation and tie order; count omitted candidates. The train model sees current estimated arrivals derived from present state, not the generator's future ground truth. Every baseline receives the same permitted data.

Do not expose an individual passenger's future sampled walking-completion time. The model can see passengers already waiting or known to be walking and an estimate based on the declared walking model. Keep the same observation for two runs differing only in a hidden walking draw. Explain that exact aggregate passenger demand/state is a simulator assumption, not a capability established for real MTA operations.

Three actions request 0, 0.5, or 1 times the permitted speed. At a station 0 means hold with doors open if permitted, and positive speed requests departure after mandatory service. At the holding limit, mask discretionary holding only if a legal departure exists. Always retain a physically safe action; protection can still block an action the public mask allowed. Record that block without exposing a hidden fault through the mask.

### Two reward modes, with explicit episode handling

Part 1: each train gets +1 per required stop completed once in order; trip completion is a true learning terminal, although the vehicle continues. Sparse stop rewards and all other NYC departures from the German setup are recorded in `recreation_deviations.md`.

Part 2: train both the stop-only and transfer-aware versions with persistent **physical vehicle** IDs across trips. This keeps transfer benefits after an incoming trip ends within the same learning episode. Use the same lifecycle, observation features and training scenarios for both versions. This is a stated extension, not a claim of exact DB reproduction.

For the initial transfer-aware version use one shared reward per 20-second interval:

`r_team = (S + eta*C - lambda*P - mu*U) / N`

`S` is completed required stops by the controlled services, `C` is successful planned passenger transfers counted once, `P` is passenger-minutes accumulated during this interval by everyone in the experiment who has arrived but not finished, and `U` is the number unfinished at a true episode end (zero otherwise). `N` is the fixed controlled fleet size for the scenario, including inactive vehicles, not a model-dependent count; background traffic has no learning-agent ID. Every controlled physical-vehicle agent receives this same reward. This deliberately uses a shared objective rather than inventing an unverified per-train responsibility rule. Compare against a **shared stop-only** reward `S/N` to isolate the passenger terms. An individual-stop version remains the Part 1 reference, not the clean reward-only comparison.

All physical agents, including idle ones, have a transition each interval; inactive agents have a single no-op action and an activity flag. Count that cost in profiling. Start development with eta=1 reward per transfer, lambda=0.1 per passenger-minute, mu=1 per unfinished passenger, and check values 0.5x/2x on development cases; these numbers are proposed, not calibrated. Reward magnitudes and completion metrics must be logged. Choose a frozen setting that passes the holding tests before final training, not the one that scores best on final tests.

Training scenarios initially contain one complete service day plus a two-hour finish period; include weekday and weekend days and varied starting states across training. Part 2 training may end only after the declared scenario horizon/finish period, with `U` charged once to the final transition and bootstrap zero. A collector stopping for a checkpoint or quota is not an episode ending: save the continuation and do not charge `U`. Test horizons remain seven and 28 days. Report the training/test horizon difference.

In both parts, a genuine finite scenario end terminates any still-active learning episode; a temporary data-collection cutoff does not. Add remaining scenario time and finish-period status to both compared models' observations. For Part 2, the no-new-passenger/no-new-trip finish-period rule matches evaluation. Capture an unfinished penalty once before closing the final returns, never once per three-step buffer flush. Preserve one elapsed-time clock for all reward terms.

### APEX implementation settings

Start with two hidden layers of 256 units, dueling value/advantage heads, three-step returns, replay capacity 100,000, batch 256, Adam learning rate 0.0001, gradient-norm clip 10, target copy every 2,000 learner updates. Discount is `2**(-elapsed_seconds/1200)`. Initial prioritized replay alpha=0.6, beta grows 0.4→1 over the declared training budget, and priority epsilon=0.000001. Use weighted squared TD loss; stop gradients through targets/weights. All are proposed defaults.

Use 5,000 collected transitions before learning. After that, permit one update per 256 newly accepted transitions (one sampled item per collected item on average). Actor epsilons: one worker 0.1; two workers 0.05/0.3; four workers 0.02/0.05/0.1/0.3. Fix these across reward comparisons. At least two concurrent collecting processes must work to describe the result as distributed APEX; four is not mandatory.

Workers compute initial priorities using their local online/target model snapshots; the learner replaces them after training on an item. Refresh both snapshots every 1,000 worker decision ticks initially; log version lag. Masks apply to exploration and the online argmax in the target. Terminal items omit argmax entirely. Per-agent return buffers never join different agent episodes. For variable duration, multiply per-step discounts rather than assuming three identical steps.

Use `spawn` processes; each simulation worker owns CPU inference and limits BLAS/PyTorch threads to one initially. One learner owns replay and all weight updates. Bounded queues (initially eight batches of 256 items per worker) exert backpressure rather than growing indefinitely. Weight delivery keeps only the latest version. Reject stale priority updates for overwritten replay slots using `(slot, generation)` IDs. Stop all processes on a worker crash and mark the run incomplete; do not quietly train on fewer workers.

The learner is the sole owner of accepted-transition and update counters. Assign each worker a finite collection quota; drain and acknowledge in-flight batches before closing a quota, without resetting environments. Reject duplicate batch IDs. Define final training size by accepted transitions, not wall time or workers' attempted sends. Allow only the deterministic partial final batch needed to meet that size. Credit the same replay-sample/update ratio to both compared models and finish all budgeted updates before checkpoint selection.

CPU is the correctness baseline. Benchmark the learner on CPU and Apple's MPS device after tests pass; do not claim a GPU benefit before measurement. Use CPU copies of weights for workers. See [PyTorch MPS guidance](https://docs.pytorch.org/docs/2.15/notes/mps.html) and [multiprocessing guidance](https://docs.pytorch.org/docs/2.15/notes/multiprocessing.html); exact dependency versions are selected in Task 1.1, not inferred from the documentation URL.


## Final experiment and compute budget

No fixed 928-run promise. Before final training write `experiment_manifest.json` containing chosen dates, train/passenger/scenario counts, calendars, data hashes, assumptions, observation and reward schema, worker count, training transitions, update ratio, evaluation repetitions, and checkpoints. Derive total runs programmatically from the manifest rather than hand-maintaining a count.

Required comparisons:

1. L-only recreation versus both simple train-control methods under normal service.
2. Normal-service versus disruption-trained models under identical disruption assumptions, on both simulations.
3. Expanded shared stop-only versus transfer-aware models under the same disrupted training/testing settings, plus timetable and the simple connection-holding baseline.
4. Seven-day and 28-day continuous tests for each final configuration, with weekly summaries inside the longer runs.

Use three independent trained models per learned condition as the initial target. Choose scenario repetitions after profiling; fewer repetitions must be declared before tests and accompanied by individual outcomes rather than strong significance claims. Train and validation seeds are separate from test seeds. Checkpoint selection uses the same fixed validation mixture and rule within each comparison (primary completion, then lower passenger time where applicable); freeze the rule before final training. Inspecting a test and then tuning invalidates its untouched-test status.

Every compared trained model runs on every chosen scenario in its comparison. Report per-scenario differences averaged across training repetitions, each trained model's results separately, and intervals resampling whole scenarios rather than individual passengers/trains. Such intervals describe scenario variation conditional on those few trained models; do not claim precise confidence about all possible training runs. If too few scenarios are affordable, report raw paired outcomes and avoid a misleading interval.

Historical calibration is separate from synthetic test seeds. Select a bounded development extract, deduplicate all revisions of each event and connected planned-work campaign, and record category-to-mechanism mapping to prevent counting the same breakdown in two sources. Do not call previously inspected periods untouched tests. If a historical validation period is used, keep complete event histories in one chronological partition. A synthetic held-out seed demonstrates control performance on the chosen model, not accurate forecasting of real incidents. Within each training comparison, require coverage of all seven day-types/dates in a chosen weekly calendar across episodes before accepting the frozen equal transition budget as sufficient.

Warm-up: run 24 nominal hours under one fixed timetable method, save train/passenger state, then clone it for compared methods. Score only the declared post-warm-up cohorts; retained earlier passengers/trains still affect service. Check a 48-hour alternative in development. Distinguish physical elapsed seven/28 days from service-day calendar timestamps, including daylight-saving changes. Core dates should avoid a DST boundary initially; tests must still cover conversion behavior.

Report unfinished passenger elapsed time as a lower bound, not completed journey time. Compare aggregate passenger-minutes and completion together. A fixed two-hour finish period is not evidence all backlog cleared. After a controlled blockage, plot delays/queues against the paired no-blockage run; use a development-frozen threshold only if reporting a single recovery number. Otherwise report curves and whether recovery was observed before cutoff. Do not restore the arbitrary one-extra-train/15-minute rule as an MTA standard.

Budget equation: `estimated hours = training transitions / measured transitions-per-second / 3600 + sum(evaluation simulated seconds / measured simulated-seconds-per-wall-second) / 3600 + validation/reporting allowance`. Include warm-up, finish periods, storage, failed-run contingency and 1.5x timing margin. Count tuning runs, not just final models. Measure demand-heavy and disruption-heavy cases as well as nominal service.

For scale intuition only, 300 controlled vehicles sampled every 20 seconds produce 1,296,000 transitions per simulated day in Part 2; 300 is an example, not a measured fleet count. Estimate replay bytes from the actual observation dimension (`100000 * (2 * observation_dim * 4 + other item bytes)`) and add worker queues, snapshots, optimizer, and passenger arrays. Build a projection table for each final configuration using the measured fleet and demand, not the L-only example.

CLI contract (implemented progressively through Stages 1–6): `build-data`, `validate`, `simulate`, `train`, `profile`, `evaluate`, and `report`. Every command takes `--config <path>` except `report --run-index <path>`. Commands that consume data also accept the immutable input-manifest path from config; `evaluate` requires an experiment manifest and rejects missing model hashes. Write exit code 0 only for a completed valid artifact, nonzero for invalid/incomplete runs. Planned final entry point: `rtk proxy python -m mta_rl.cli evaluate --config configs/evaluation.toml`. No command here has been implemented yet.

Proposed laptop guardrails: cap total project resident/unified memory at 20 GiB on the previously inspected 32 GB machine, stop on sustained swapping or approaching that cap, and reserve 25% disk free space. Confirm current free memory/disk before runs. Use compact arrays and incremental summaries; never keep all passenger trajectories or all step states in RAM. Start with a 30-minute measured pilot, not an overnight training promise. Cloud compute remains a separate user decision.


## Review focus and stopping conditions

These cases have named tests above and must stay covered:

1. Geometry connects unrelated tracks or removes shared-track competition — Tasks 1.1, 2.1, 2.4, and 3.4.
2. Late/disabled trains or denied passengers disappear from results — Tasks 2.2, 2.3, 3.5, 4.2, 5.1, and 6.1.
3. A reward encourages indefinite holding or loses benefits across trips — Tasks 2.3, 2.4, and 3.4.
4. Hidden incident information enters observations, masks or baseline choices — Tasks 3.1, 3.2, and 3.4.
5. A 28-day run loses state after restart, midnight, memory pressure or a worker failure — Tasks 1.1, 3.2, 3.3, 3.5, 4.2, and 5.1.

An unresolved essential physical connection, infeasible nominal service, incorrect reward arithmetic, failed conservation check, or unrecoverable checkpoint blocks the next milestone. Compute shortage triggers an explicit change in budget, calendar, or scope; it must not silently shrink the connecting-service set or remove the 28-day study. If shared reward fails the toy holding tests, revise weights/observations using development cases before any final tests.


## Evidence and delivery status

Primary local sources: `HANDOFF.md`, `MTA_MODERN_L_INFRASTRUCTURE.md`, `wiki/DATA_CATALOG.md`, `wiki/DECISIONS_AND_GAPS.md`, and the paper texts under `research_papers/`. The actual geometry, calendar, and transfer files are inputs, not proof that a simulator is validated. Public algorithm background is [APEX](https://arxiv.org/abs/1803.00933); the original recreation target is [the DB experiment](https://stefanbschneider.github.io/assets/other/marl_itsc2024v2.pdf).

This deliverable is a reviewed plan. The archive check and feed-schema inspection were executed. All proposed implementation tests, runtime estimates, training jobs, and final studies remain unexecuted. The companion review log records findings and changes from each review pass.

