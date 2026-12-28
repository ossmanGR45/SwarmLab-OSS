# SL-039 · Does a longer training schedule improve survival?

**Draft v1, revision 2 for owner review. No training or evaluation authorized by this document.** Supersedes draft 1 at `c903d44`. Based on [SL-038](FOOD_RESULTS_V1.md) at `0869189`. Approval applies to this study only. No new default, release or changes to accepted scientific rules.

## Decision requested

Approve **20, 50, 100, 500 and 1,000 episodes**, 20 independent training replicates and 30 fresh evaluation worlds. The primary comparison is **1,000 versus 20**. Intermediate budgets show when gains appear or level off. [ADR 0011](../docs/decisions/0011-extended-training.md) allows extended schedules. It does not approve running this study.

| Episodes | Checkpoint schema | ε at episode 20 (rounded) | Planned agent-ticks per schedule |
| ---: | ---: | ---: | ---: |
| 20 | 1 | 0.050 | 20,000 |
| 50 | 1 | 0.632 | 50,000 |
| 100 | 2 | 0.818 | 100,000 |
| 500 | 2 | 0.964 | 500,000 |
| 1,000 | 2 | 0.982 | 1,000,000 |

The hypothesis is that the 1,000-episode schedule increases the fraction alive after 100 ticks. In the prior audit frozen agents skipped all 574 legal Harvest decisions. In 517 cases the relevant entry already had training updates. Extra training could change the ranking of available actions or reinforce the existing preference for resting and waiting. Preserve improvement, harm and null results.

## What changes

- Use the [SL-020 control](evaluation-v1/plan.json) throughout. World v1, 10 × 11 grid, ten agents, 100 ticks, starting energy and cap 100, 50 credits, no shocks. Hold the economy, RNG streams, action order, masks, independent float32 tables, encoding and reward at v1. Use alpha 0.10 and gamma 0.95. No tuning or adaptation.
- For each replicate, start **five separate zero-initialized learners**. Use the first B roots of the same ordered list of 1,000 for budget B. Carry tables by agent ID across fresh worlds within each schedule. No checkpoint selection. The 20-episode arm reproduces the original budget on fresh training roots. The historical checkpoint stays outside the estimates.
- Follow the existing linear schedule for episode j from 1 to B, ε = 1 − 0.95 × (j − 1)/(B − 1), with exact endpoints 1 and 0.05. The mean across episodes is 0.525 for each schedule. Actual exploratory exposure depends on survival. Record epsilon and acting decisions per episode. This estimates the effect of extending the entire schedule, including slower decay. It cannot isolate the effect of adding episodes at fixed exploration.

## Root assignment and freeze

For each label below, take the first eight SHA-256 bytes of its ASCII text as an unsigned big-endian integer. Serialize roots as decimal strings. Use one-based indices padded with zeros to two digits for replicates and worlds and four for episodes.

| Purpose | Label or roots | Reuse |
| --- | --- | --- |
| Training | `SwarmLab/SL-039/v1/train/{rr}/{jjjj}` | rr 01–20, jjjj 0001–1000. Prefix shared across budgets only within replicate. |
| Development | 38001–38010 | SL-038 worlds, diagnostics only |
| Evaluation | `SwarmLab/SL-039/v1/eval/{ww}` | ww 01–30, same worlds for every frozen model and baseline |
| Bootstrap | `SwarmLab/SL-039/v1/bootstrap` | Analysis only |

Before execution, commit the approved protocol, expanded manifest, normalized configuration, runner and analysis code. Verify uniqueness across distinct labels and disjointness of new roots from development, prior training, pilot, seasonal and historical evaluation roots, and engineering seed 42. Stop on overlap. Use an empty tuning set. Declare all 30 evaluation roots in each checkpoint. Keep development evaluations on independent frozen copies outside the held-out comparison.

1. After approval, test the runner on development data, including digest parity with instrumentation off, contested transfers, empty denominators and bootstrap fixtures. Freeze code, dependency lock, protocol and seed hashes before the study. Record build, platform, CPU, RAM, versions and clean Git revision.
2. Train every schedule once, in replicate order and ascending budget. Atomically save all 100 completed checkpoints and manifests. Compare pre-save and reloaded frozen action sequences and final hashes on development root 38001. Use the reloaded case once in development summaries. Freeze all checkpoints before opening evaluation outcomes. No stopping, tuning or exclusions based on development performance.
3. Evaluate all 100 models on the ten development and 30 evaluation worlds separately. For each world run frozen zero, heuristic and uniform legal random once each as shared references. Reset streams per world, disable learning and Q exploration, load fresh frozen tables and check bytes before and after. Match initial state hashes across arms on each world. Require identical scheduler roots and scenario settings. Reconcile Harvest, Eat and Buy executions against the ledger by agent and tick, including both food and credit transfers for Buy. Preserve the original study and selected Agent 6 replay separately.

## Outcomes in reporting order

1. **Primary** — fraction alive at tick 100, out of the ten initial agents. Estimate the mean paired difference in percentage points, 1,000 minus 20, over the complete 20 × 30 grid.
2. Mean fraction alive over the horizon equals the sum of post-metabolism living counts divided by 1,000. After observed extinction all remaining survival counts are zero. Do not invent decisions beyond termination.
3. Use [SL-038 definitions](FOOD_PROTOCOL_V1.md) for Harvest and Eat and extend to Buy. Report living decisions, distinct agents with access, legal counts, choices, conflicts, executions, units, choices/legal and executions/choices. Report agents eating at least once per ten starts and meals per initial agent even when Eat is never legal. Report pooled counts separately from equal-weight case averages. Use null with a reason for zero denominators. Pair rates only where both are defined and list excluded cells.
4. Record training visits, selections and updates by agent, row and intended action. Report updated entries divided by 23,760 possible entries and by distinct legally visited entries. Report strictly lower Harvest values versus ties among missed opportunities. Record CPU and wall time, ticks, decisions and bytes per phase and budget. Show incremental training cost per percentage point of positive mean horizon gain, undefined for a nonpositive gain.
5. Plot development means by budget with individual replicate traces for horizon survival, average survival, meals per initial agent and updated-table fraction using the fixed 23,760-entry denominator for the plateau rule. Flag a possible development plateau only when both final absolute mean changes (100 to 500 and 500 to 1,000) are below one percentage point for each survival measure and coverage, and below 0.1 meals per initial agent. These proposed tolerances are descriptive. A flat zero result does not establish convergence.

## Uncertainty and interpretation

For each replicate and world subtract the matched 20-episode outcome from the 1,000-episode outcome. Average the differences with equal weights. Report replicate means across worlds and world means across replicates, with medians, ranges, sample standard deviations and counts of positive, tied and negative replicate means. Agents interact and the same worlds recur across models. The 600 cells are dependent.

Use 10,000 crossed bootstrap draws. Initialize Python Random with the analysis root. For each draw sample 20 replicate indices with replacement, then 30 world indices with replacement, using Random.choices. Use their Cartesian product with multiplicities for every arm. Reuse these indices for all contrasts. Report nearest-rank 2.5th and 97.5th percentiles of paired means (sorted positions 250 and 9,750). Also report intervals resampling only rows and only columns from the same draws. Baseline-only summaries vary by world alone. For conditional rates use defined pairs in each draw, disclose empty draws and suppress intervals if any draw is empty or fewer than two distinct indices on either relevant axis contribute.

Call the primary result evidence of improvement only if the complete-grid joint interval lies wholly above zero, and evidence of harm if wholly below. Otherwise report uncertainty, explicitly distinguishing identical observed zeros from equivalence. Report all four adjacent increments and each intermediate budget versus 20, each learned budget minus each shared baseline and all secondary outcomes descriptively with unadjusted intervals. No automatic change of default. The sample sizes are a feasibility choice with limited precision for rare survival and no formal power guarantee.

## Resources, failures and review

One local CPU process. Plan 33,400 training episodes, 1,000 development and 3,000 held-out learned cases, 120 shared baseline cases and 100 additional pre-save checks. Total 37,620 episodes, at most 3,762,000 ticks or 37.62 million agent-ticks across schedules and evaluation. Engineering fixtures are separate. No adaptive expansion.

Using [SL-038 timings](../planning/STATUS.md#sl-038-food-audit), 3.58 CPU seconds and 3.86 wall seconds for 120 mixed episodes scale to roughly 18.7 CPU minutes and 20.2 wall minutes for simulation at the same average cost. The 60 compressed records used 456,461 bytes and an archived checkpoint used 128,634 bytes. At those averages the projected records and 100 checkpoints total about 299 MB before coverage, plots and analysis. These are estimates. Profile actual development costs before evaluation. Cap the full study at 60 minutes wall time, 30 seconds per episode checked between ticks, and 1 GiB local output. Log limits and stop before exceeding the storage cap.

Keep raw observations, per-case seeds, checkpoint and action hashes, stop reasons, prefixes, failures and missing pair IDs. No replacements or imputation. An isolated timeout leaves its cell missing, with failed training removing that model's downstream cells. Report complete-pair descriptive means and counts if incomplete. Withhold the primary decision and grid intervals on an incomplete survival grid. Stop and invalidate on seed overlap, integrity or parity failure, or global cap. Document deviations and seek review before a rerun. Independently verify summaries from saved records and replay the first evaluation world for replicate 01 at all budgets and all three baselines before sign-off. Keep verification replays separate from study counts and resource estimates.
