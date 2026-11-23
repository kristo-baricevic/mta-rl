# MTA implementation plan — review findings and fixes

Reviewed 16 November 2026 in the main agent. These are three separate checks of the written plan, not independent reviewers or tests of implemented software. A pre-review draft is preserved at `work/mta_plan_before_reviews.md` in the working folder.

## Review 1 — Does the experiment answer the user's question?

Checked the accepted scope against the proposed rewards, model inputs, episode endings, comparisons and outcome calculations.

| Finding | Fix in final plan | Verification required during implementation |
|---|---|---|
| Earlier material treated disruptions as the second goal and included unsupported train route choices. | Scope now fixes L recreation first, passenger transfers second; speed/holding only, prescribed physical routes. These corrections were carried into the initial draft and checked in this pass. | Tasks 1–4: fixed-path actions, L-only feasibility, full-stop coverage. |
| A transfer may succeed after the arriving train ends its service trip. Trip-ending learning could lose the benefit. | Part 2 keeps physical-agent histories across trips. Both compared Part 2 rewards use the same lifecycle. | Task 8: success after trip reassignment reaches the continuing episode. |
| Vague per-train passenger responsibility could drop or double-count costs and transfer credit. | Specify an initial shared reward with fixed fleet normalization, count transfers once, compare against shared stop-only control. Exclude non-learning background vehicles from normalization. | Tasks 7–8: conservation, shared-reward accounting, active fleet changes. |
| The simulator knows future walking draws and incident ends; allowing this into model inputs would make transfer decisions artificially easy. | Explicitly hide sampled walking completion and future incident revisions. Permit only current observable counts and estimates. | Task 4: change hidden futures while preserving the current state; observations/masks must match. |
| True end of a training scenario was not distinguished clearly enough from a collector stopping temporarily. | Define scenario terminal flags, one-time unfinished penalty, remaining-time observations, and continuation on quota/checkpoint cuts. | Tasks 4 and 8: terminal vs truncation target arithmetic and one penalty only. |
| Uncertainty could be overstated by counting individual trains or passengers as independent repeated experiments. | Compare complete paired scenarios, report each trained model, qualify intervals as conditional on those models, and allow raw outcomes when repetitions are too few. | Task 9: scenario grouping and paired outcome accounting. |
| Historical calibration and held-out simulation seeds are different forms of evidence. | Require grouped event revisions, exclusive category mapping, separate development/test streams and explicit synthetic assumptions. | Tasks 1, 5, 9: provenance, counts, and no test-driven tuning. |

**Outcome:** Both user goals have explicit implementations and comparisons. Shared rewards and physical-agent episodes are proposed extensions, not historical claims about the German experiment. Their effectiveness still has to be measured.

## Review 2 — Could the simulator produce convincing but wrong results?

Traced a train from timetable assignment through movement and terminal reuse, then a passenger through boarding, walking and onward service.

| Finding | Fix in final plan | Verification required during implementation |
|---|---|---|
| Saved trips do not include vehicle blocks; the initial data may be mistaken for physical fleet assignments. | Build offline assignments explicitly and freeze the finite fleet; prohibit replacement spawning during runs. | Task 3: late train delays its next assignment; storage capacity checked. |
| Baseline task depended on an environment interface scheduled for a later task. | Task 3 now creates the non-learning environment wrapper; Task 4 extends it rather than introducing another simulator. | Tasks 3–4: shared API and a baseline run before learning exists. |
| Boarding described only as a count could let passengers board instantly or indefinitely delay door closure. | Timed boarding/alighting, committed batches, departure cutoff, and identical rules across methods. | Task 7: capacity split, exact-time arrival, continuous arrivals, and boarding completion. |
| A breakdown threshold could be implemented as an impossible instant stop. | Brake under the same movement protection, then start the declared stopped-unavailability timer. Log threshold and stop separately. | Tasks 2 and 5: failure during motion, following vehicle protection, no teleportation. |
| Adding a service could duplicate the physical track or remove background competition. | De-duplicate resources, model fixed background trips and boundary waiting, log excluded background outcomes. | Task 8: two services contend for one occupancy record; blocked boundary entry waits. |
| A passenger transfer list could be misread as train-routing links or measured walking paths. | Separate walking and track graphs; saved missing pathways become explicit assumptions; full 19-service scope remains required. | Tasks 1, 7, 8: distinct graphs, directional transfers, complete route coverage. |

**Outcome:** Resource ownership, vehicle reuse, passenger conservation and event ordering have concrete tests. Real operating rules and walking distributions are still incomplete; the assumptions file must be finished before relevant full-scale runs.

## Review 3 — Can this run reliably on the available machine?

Traced process ownership, budgets, queue sizes, restart behavior, long-run accounting and scope dependencies.

| Finding | Fix in final plan | Verification required during implementation |
|---|---|---|
| Old proposal prescribed 928 evaluations before measuring runtime. | Remove the count commitment; derive runs from a frozen manifest after profiling, retaining both required horizons and service scopes. | Task 9: generated count and cost projection, no silent scope reductions. |
| Equal wall time or loose worker counters can give one condition more training. | Learner-owned accepted-transition counts, finite worker quotas, partial final batches and exact update credits. | Task 6: duplicate IDs, budget-boundary restart, exact accepted work. |
| A checkpoint that saves only model weights cannot resume a blocked train or walking passenger correctly. | Save simulator/events/RNG/replay/optimizer/return buffers and drain acknowledged messages at a checkpoint barrier. Add evaluation restart across midnight. | Tasks 6 and 9: uninterrupted/resumed small runs and a small 28-day test. |
| Distributed collection can fill memory through queues and replay even if the neural model is small. | Bound queues; one replay owner; estimate bytes from actual observation dimension; profile demand-heavy runs; proposed 20 GiB project cap. | Task 6: stalled learner/backpressure and measured CPU/MPS memory. |
| Expanded experiments could silently inherit L-only train parameters or claim completion with a tiny transfer fixture. | Per-class parameter validation and explicit expanded-service completion gate. Small fixtures are development results only. | Tasks 1 and 8: required parameter fields and branch/calendar coverage report. |
| Command names and artifact behavior were too implicit for a fresh implementer. | Add CLI contract and required manifests, model hashes, exit codes and report artifacts. | Tasks 1 and 9: invalid/missing inputs fail loudly; complete report from saved runs. |

**Outcome:** There is a measurable execution path and explicit failure handling. No training speed, final duration or cloud requirement is claimed before a real implementation benchmark.

## Final consistency check

- Nine implementation tasks connect to the two user goals and have named files, interfaces, tests and planned verification commands.
- The plan retains all 24 L stops, all 18 connecting services, passenger transfers, and seven-day/28-day tests.
- No invented route-selection action, automatic replacement train, discarded passenger backlog, alternative-generator project or mandatory 928-run matrix remains.
- Two models in Double DQN are model copies, not two subway simulations; physical trains and collection workers remain separate concepts.
- The future simulator must pass the stated tests. No planned pytest command is reported as executed.

## Work actually verified in this planning session

- Read current repository instructions, handoff, infrastructure report, data catalog and earlier design decisions.
- Ran `rtk proxy python3 scripts/verify_archive.py`: passed, 289 files, no changes/additions in the frozen archive.
- Inspected tables and headers inside `regular_gtfs.zip`: no `block_id` in trips and no `pathways.txt`; transfers and service calendars are present.
- Checked primary GTFS and PyTorch documentation for calendar interpretation, Apple-device support and process design; linked those sources in the plan.
- Ran a document consistency check for task numbering, required scope and review links. This checks the plan text, not software behavior.

## Remaining questions that require evidence, not more prose

1. Validate operating paths, protection margins, permitted speeds, fleet/storage and terminal movements for each included service.
2. Set passenger and walking assumptions or obtain supporting data; report synthetic demand honestly.
3. Audit incident categories before fitting rates; do not claim public announcement intervals are physical repair times.
4. Measure actual L-only and expanded throughput/memory. Freeze final training duration and repetitions only after that.
5. Test whether the shared transfer reward produces useful learning at full scale. Failure is a research result or a reason for a separately labeled development revision, not permission to conceal a comparison.

No plan-level finding above is being deferred without a concrete task or gate. The remaining questions are implementation/data milestones, not completed validations.


## Follow-up — proposal-stage organization

Reorganized the plan under the six proposal stages at the user's request. Each stage now includes implementation tasks, deliverables, prerequisites, and completion checks. Shared technical decisions are preserved in a linked technical reference.

The earlier task numbers in this historical review refer to the pre-reorganization version. Their current locations are:

| Earlier task | Current task(s) |
|---|---|
| 1 — inputs | 1.1, supplemented by 1.2 coverage/assumptions |
| 2 — movement | 2.1 |
| 3 — fleet/baselines | 2.2 |
| 4 — learner | 3.1 |
| 5 — disruptions | 3.2 |
| 6 — parallelism/restart | 3.3 |
| 7 — passengers | 2.3 |
| 8 — expansion/reward | 2.4 and 3.4 |
| 9 — evaluation/reporting | 3.5, 4.2, 5.1, and 6.1 |

Added explicit tasks for freezing the compute-based experiment settings (3.6), actual final training (4.1), disruption variations (5.2), and the final report/presentation (6.2). Checked that Stage 5 uses the settings fixed before Stage 4 tests, and that a small transfer fixture cannot count as the full expanded study. Stage 2 builds physical expansion and baselines; Stage 3 adds the transfer-aware learning changes. No simulator code or training was executed.
