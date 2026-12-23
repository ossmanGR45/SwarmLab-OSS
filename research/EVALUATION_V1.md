# SL-020 held-out evaluation

Under scarcity, the trained and untrained Q-learning policies both reached extinction before 100 ticks on all 30 held-out seeds. The primary mean paired difference in horizon survival was **0.00 percentage points** with a **95% paired bootstrap interval of [0.00, 0.00]**. All observed differences were zero, so resampling these pairs produced a degenerate interval. [Prespecified protocol](EVALUATION_PROTOCOL_V1.md) · [Per-seed results and intervals](evaluation-v1/summary.json)

## Paired outcomes

All 240 planned episodes completed and contributed their observed coverage. There were 30 complete pairs for each contrast in each scenario, with no failed or timed-out runs and no missing pairs. The same 30 roots were reused across the two scenarios, so each contrast has 30 independent root units. Initial-state hashes matched across the eight runs for each root.

The measured survival outcomes were identical seed by seed in the scarcity and control scenarios. The values below apply to each scenario separately. For mean survival, the denominator is 1,000 agent-ticks per episode. The raw series ends at the observed terminal tick.

- **Trained frozen Q-learning** had 0% mean horizon survival and 59.06% mean survival across the horizon. Its per-seed mean survival ranged from 55.1% to 62.2%, with a 59.1% median and 58.4%–59.9% interquartile range. All 30 cases reached extinction after 67–81 executed ticks.
- **Untrained greedy Q-learning** had 0% mean horizon survival and 33.00% mean survival across the horizon. All 30 cases reached extinction after 34 executed ticks.
- **Uniform random** had 0% mean horizon survival and 45.47% mean survival across the horizon. The median was 45.3%, with a 43.4%–47.5% interquartile range and a 42.4%–49.7% observed range. All 30 cases reached extinction after 51–79 executed ticks.
- **Heuristic** reached the full horizon on all 30 seeds. Mean horizon survival was 97.33%, with an 80%–100% observed range and both quartiles at 100%. Mean survival across the horizon was 99.07%, with a 93%–100% observed range and both quartiles at 100%.

On the secondary mean-survival outcome, trained minus untrained was **+26.06 percentage points** with interval **[25.51, 26.60]**, trained minus random was **+13.60** with interval **[12.66, 14.46]**, and trained minus heuristic was **−40.00** with interval **[−40.74, −39.23]**. At the horizon, trained minus heuristic was **−97.33** with interval **[−99.00, −95.00]**, and trained minus random was **0.00** with interval **[0.00, 0.00]**. The secondary intervals are unadjusted. [Exact estimates and group distributions](evaluation-v1/summary.json)

## Interpreting the scarcity condition

The shock activated in all 120 scarcity runs. A descriptive execution check found that it suppressed 90 units of regeneration across 28 random runs and one unit in one trained run during the scheduled window. Every condition and seed had the same survival path, action digest and final-state hash as its matched control. This intervention did not isolate a survival response in the selected scenario.

None of the 120 scarcity runs met the v1 energy-recovery criterion. Ninety ended in extinction and the 30 heuristic runs reached the horizon without the required recovery streak. The trained table delayed extinction relative to the untrained table in this experiment. The study measures variation across evaluation roots for one checkpoint and one training schedule, within this synthetic world and shock. It does not estimate how retraining, stronger scarcity, or real populations would behave.

## Provenance and reproduction

The protocol and runner were committed at `5ba63e8` before training. The trained table and freeze record were committed at `8435688` before evaluating a held-out root. The raw header identifies this clean runtime revision, runtime tree, lockfile digest, versions and host. The measurement host ran Windows 11 x64 and CPython 3.14.6 on an AMD Ryzen 5 7535HS with 12 logical CPUs and 16,452,968,448 bytes of reported RAM.

- [Seed and scenario manifest](evaluation-v1/plan.json) preserves the ordered training, held-out, pilot-exclusion and analysis roots.
- [Checkpoint freeze record](evaluation-v1/freeze.json) includes all 20 training episode reports and digests for the [checkpoint](evaluation-v1/checkpoint.json), trained table and zero table.
- [Raw tick records](evaluation-v1/raw.jsonl.gz) contain a JSON header followed by one JSON object per episode, including the normalized configuration, table identity, initial and final state digests, action digest, terminal reason, coverage and metrics. The compressed file's SHA-256 is `6aa5cf28af4d4c485479090d5b6c315a28ed2b2cd363c03b2c3425ab019933b5`.
- [Summary](evaluation-v1/summary.json) contains the outcomes and available pair denominators, all twelve contrasts, per-seed differences, recovery counts and uncertainty. The analysis followed the [frozen protocol](EVALUATION_PROTOCOL_V1.md).

The original checkout was `9ec4967`. The clean distribution preserves the frozen runtime and study inputs on a separate `study-v1` branch. The historical commit IDs above are provenance identifiers. In a full Git clone of the clean distribution, run `git worktree add --detach ../swarmlab-study origin/study-v1` and open a terminal in that directory. A source ZIP lacks the Git tree needed for verification.

The [operator guide](../docs/DEPLOYMENT.md#research-artifacts) covers installation and interactive reproduction for the current candidate. The freeze record validates the full backend source tree. `verify` recomputes the saved summaries and intervals from the compressed tick records. `replay` re-executes the prespecified seed `189176112453944855` for all eight scenario and policy combinations, checking every recorded field apart from elapsed time. `run` can reproduce the full study in a new output directory while retaining the canonical records.

```powershell
uv sync --project backend --locked
uv run --project backend --no-sync python research/run_evaluation.py check-plan
uv run --project backend --no-sync python research/run_evaluation.py verify
uv run --project backend --no-sync python research/run_evaluation.py replay
uv run --project backend --no-sync python research/run_evaluation.py run --out artifacts/sl-020-repeat
```
