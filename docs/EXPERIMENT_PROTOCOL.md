# Experiment protocol

The master plan requires controlled, reproducible comparisons. [Metric contract v1](#metric-contract-v1) defines the committed measurements. Record analysis deviations before inspecting final evaluation results.

## Design and execution

1. Define the hypothesis, scenario, policies, primary outcome, observation window and analysis plan. Candidate questions include survival across policies, recovery after scarcity, wealth inequality, learned versus untrained Q-tables and scaling with population.
2. Prespecify pairings and exclusions. Vary the intended treatment and match world configuration, environment initialization, starting population, scheduled shocks and scheduler seed across policies. Test random, heuristic and frozen Q-learning baselines. Include an untrained Q-table when attributing an effect to training. Diverging trajectories after different actions are expected.
3. Use disjoint seed sets for training, tuning and held-out evaluation. Start with at least 10 paired held-out seeds per condition and use 30 if resources allow. Record root and stream derivation versions and a complete seed manifest. Use a paired seed as the statistical unit. Keep adaptation separate from frozen evaluation.
4. Persist the normalized configuration, initial condition identifier, event schedule, seeds, code/commit and dirty state, locked dependencies, policy/checkpoint identity, OS, CPU and RAM, raw measurements, terminal status and failure reasons. Keep checkpoints and experimental artifacts traceable to a manifest.
5. Compare paired effects and show distributions, uncertainty and pair counts. Candidate display uses medians and quantiles for descriptive data plus a seeded bootstrap interval over paired differences. State interval method, level and limitations. With very small samples share the per-seed values and avoid definitive rankings. Report unsuccessful runs and the impact of missing pairs. Do not silently drop failures or tune on held-out results.

## Metric contract v1

Record zero-based tick metrics from the post-metabolism state. Record the initial snapshot separately. Sample a snapshot after every configured number of completed ticks and on the final committed terminal tick, counting a terminal tick on the sampling grid once. Store numerator, denominator and units where meaningful. JSON uses `null` with a reason for undefined values. CSV exports an empty value and companion reason. Aggregate uncertainty across seed pairs.

| Metric | Definition |
| --- | --- |
| Survival | Living agents divided by initial cohort size. Report at the common evaluation horizon. For extinction, survival remains zero through the horizon as an explicit terminal interpretation. |
| Mean energy | Sum of living-agent energy divided by living-agent count. Report undefined when none survive and show the living count next to the estimate. |
| Median wealth and Gini | Use initial-cohort agent balances, including zeros after death and excluding the treasury. Median uses the center value or mean of the two center values. For values `x_i`, Gini is `sum_ij(abs(x_i-x_j)) / (2*n*sum_i(x_i))`. All-zero positive-size cohorts have Gini zero by convention. Also report survivor-only wealth when prespecified. An empty cohort is undefined. |
| Trade volume | Count executed buy and sell food units per tick. Report gross credits as a separate measure. Exclude transfers for work and inheritance. |
| Resource efficiency | Food consumed divided by food available. Available food is stock across patches, agents and market at interval start plus food regenerated during the interval. Compute both each tick and across all observed ticks. `no_food_available` marks a zero denominator. |
| Cumulative reward | Sum tick rewards over all initial-cohort agents divided by initial cohort size. Retain per-component totals and raw observation counts. `rewards_unavailable` marks incomplete reward recording. Use reward v1 across the paired policies and record it independently of learning. |
| Recovery time | Use a prespecified shock with trigger `s` and exclusive end `e`. Compare living-agent mean energy against 90% of the arithmetic mean of the 20 per-tick means immediately before `s`. Starting at tick `e`, find the first five consecutive observed ticks meeting the threshold and report the first tick in that streak minus `e`. Report `no_shock`, `missing_baseline`, `extinction`, `not_observed_by_horizon` or `run_incomplete` where the criterion cannot be observed. |
| Runtime, peak RAM and throughput | Wall seconds from initialization through last headless step, peak resident memory in bytes, and executed ticks divided by wall seconds. See [Performance](PERFORMANCE.md) for measurement protocol. |

Avoid extrapolating energy or trade values after extinction without a prespecified interpretation. Align tick series by coordinates and horizons and visibly mark different coverage. Report early stops, cancellations, reward hacking, nonstationarity and sensitivity to rule changes. Synthetic findings are conditional on the world model and provide no real-world validation.

`MetricsCollector` consumes committed market `TickResult` records in order. Its coverage includes the intended horizon, observed ticks, sampled snapshots, terminal reason, horizon survival, interval resource efficiency and recovery. A partial run reports `horizon_unobserved` for survival. Extinction supplies zero horizon survival without fabricating later measurements. The mean-energy metric reports `no_living_agents` with denominator zero. `PolicyEpisode(measure_rewards=True, reward=...)` exposes the committed reward components through `last_rewards` without enabling learning.

## Interactive comparison

Compare stored measurements on absolute zero-based ticks, with each run's planned horizon, observed coverage, status and stop reason. Choose a common tick for the numerical summaries. The plot displays a bounded set of actual observations on shared coordinates. An undefined or unobserved sampled coordinate leaves a gap. An extinct completed run contributes zero to the survival outcome at a later analysis tick within its planned horizon, with the extinction interpretation identified. The series itself ends at the final committed observation. Other absent outcomes remain undefined.

Pair seeds only when each group contributes one run for the root seed and those runs share grid, starting resources and population, horizon and normalized event schedule. Snapshot cadence may vary. A group must have a consistent policy, run mode, checkpoint table and exploration setting for pairing. Online adaptation remains descriptive. Known differences in run build, Python, source revision or dependency lock disqualify an affected pair. Pairing checks available provenance and does not certify independent held-out sampling. Suspect or incomplete pairs remain visible with their reason and do not contribute to the difference summary. If matched seeds span different scenarios, show the individual differences and omit their pooled summary.

Group summaries describe available outcomes. Matched differences use candidate minus reference and report the empirical median and full range of the available pairs. The range describes observed variability. A confidence interval requires a prespecified held-out evaluation with independently established sampling and pairing, covered by SL-020.

The [SL-020 protocol](../research/EVALUATION_PROTOCOL_V1.md) freezes the study before measuring held-out roots. The [evaluation report](../research/EVALUATION_V1.md) links the measured episodes, checkpoint, seed manifest, uncertainty estimates and reproduction commands.

## Decision comparison

Align two terminal recordings by zero-based decision tick and stable agent ID. Count each shared living decision once. Compare the recorded environment and agent inputs including legal options, then intended action, execution and conflict, and finally settled state and reward components. Policy identity, policy-specific values and rule labels are explanatory metadata. Same-tick differences are simultaneous. Agent ID only orders navigation.

For **first divergence**, require equal seeds, scenario fields including events and duration, and matching recorded build fields. Missing source revisions on both sides cannot establish binary identity. Start with all agents alive. Require every living agent on both sides at every tick from zero through the first different intended action, updating membership from the recorded settled states. A missing tick, omitted live agent or earlier membership difference prevents verification even if subsequent samples agree. Later missing coverage does not erase a verified prefix.

Use **first observed action difference** for partial evidence or descriptive comparisons under different conditions. A zero count of shared decisions is insufficient evidence. No observed difference is a statement about covered samples only. Carry no decision past extinction. Read held maps as context only. No causal attribution or general policy ranking follows from a single pair.
