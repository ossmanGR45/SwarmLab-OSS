# SL-039 · How much training helped?

**Survival at tick 100 rose from 0.73% after 20 training episodes to 63.38% after 1,000.** The paired gain was **62.65 percentage points** (95% joint bootstrap interval 58.75 to 66.40). All 20 replicate averages improved. The rule-based reference still led at 96.67%.

[Open the offline charts](budget-results-v1/index.html) · [Study protocol](TRAINING_BUDGET_PROTOCOL_V1.md) · [Seed manifest](budget-v1.json) · [Verification](../planning/STATUS.md#sl-039-study-verification)

## Held-out results

| Schedule | Alive at tick 100 | Horizon survival | Mean share alive | Ate at least once | Meals per start |
| --- | ---: | ---: | ---: | ---: | ---: |
| 20 | 44 / 6,000 | 0.73% | 65.59% | 1.52% | 0.10 |
| 50 | 46 / 6,000 | 0.77% | 67.91% | 1.02% | 0.08 |
| 100 | 617 / 6,000 | 10.28% | 73.17% | 10.95% | 0.87 |
| 500 | 3,772 / 6,000 | 62.87% | 83.44% | 72.93% | 10.95 |
| 1,000 | 3,803 / 6,000 | 63.38% | 82.88% | 83.63% | 11.94 |
| Rule-based | 290 / 300 | 96.67% | 98.83% | 96.67% | 7.12 |
| Random | 1 / 300 | 0.33% | 46.04% | 64.33% | 1.39 |
| Zero table | 0 / 300 | 0% | 33.00% | 0% | 0 |

Each learned schedule used 20 fresh training replicates crossed with 30 common evaluation worlds. Baselines ran once per world. Ten agents in the same world interact. The paired analysis accounts for shared training and world draws. The 6,000 lives are descriptive counts. Each case contributes equally to the survival estimates. Extinction contributes zero survival thereafter.

The 1,000-episode schedule improved mean survival over the full horizon by 17.28 points versus 20 (95% interval 15.34 to 19.19). Its horizon survival trailed the rule-based policy by 33.28 points (28.78 to 37.73). Only the horizon contrast between 1,000 and 20 was primary. Other intervals are descriptive and unadjusted.

## Where the gain appeared

| Change | Horizon difference in points | 95% joint interval | Replicates up / tied / down |
| --- | ---: | ---: | ---: |
| 20 to 50 | +0.03 | −1.35 to +1.32 | 4 / 11 / 5 |
| 50 to 100 | +9.52 | +7.23 to +11.98 | 20 / 0 / 0 |
| 100 to 500 | +52.58 | +47.92 to +57.07 | 20 / 0 / 0 |
| 500 to 1,000 | +0.52 | −2.87 to +3.92 | 10 / 0 / 10 |

**Use 500 episodes as a candidate comparison budget for the next experiment.** It took 18.18 seconds per learner versus 37.39 seconds at 1,000, counting training episode execution. The final doubling yielded an uncertain horizon gain and a −0.56 point change in average survival (−2.42 to +1.29). This does not establish equivalence or an optimal budget. The default remains 20.

The 10,000 prespecified paired resamples used the same replicate and world indices across schedules. For 1,000 minus 20, resampling training alone gave 59.28 to 65.88 points, worlds alone 60.97 to 64.20. Across 20 replicate averages the median gain was 63.50 points (range 47.33–76.00, sample SD 7.65). Across 30 world averages the median was 62.75 (51.00–72.50, SD 4.59). All 600 primary pairs were complete.

## Meals and missed opportunities

The original [food audit](FOOD_RESULTS_V1.md) described one checkpoint on development worlds. Its zero harvests do not generalize to every 20-episode learner. The new 20-episode models harvested 394 times in 52,853 legal decisions. At 1,000 they harvested 74,290 times in 234,298 legal decisions. All chosen Harvest, Eat and Buy actions in held-out evaluation executed. The remaining misses happened at choice time.

- **Food acquisition changed.** At 1,000 episodes, 5,691 of 6,000 starts had Harvest access and 5,107 actually harvested. Buy was legal 7,194 times and never chosen. Of 160,008 skipped harvest decisions, 159,923 favored a strictly higher Q-value and 85 were ties. A legal harvest need not be useful.
- **Conditional rates can hide a lack of access.** Only 142 of 600 cases after 20 episodes ever had a legal Eat decision. At 1,000 every case did. On the 142 defined pairs the Eat choice-rate difference was +12.00 points (−16.63 to +38.07). All 600 pairs contribute to meals per start, which increased by 11.84 (11.05 to 12.63). Buy executions per choice at 1,000 are undefined because there were no choices.
- **More eating did not guarantee survival.** From 500 to 1,000 episodes the share eating rose 10.70 points (7.05 to 14.02). An exploratory accounting found 1,624 versus 982 deaths without a meal and 604 versus 1,215 deaths after a meal. These groups change membership across policies. The additional 642 eaters coincided with only 31 more survivors. The rule-based policy had fewer meals per start and greater survival. Meal timing and energy use deserve further investigation.

## Limits and next decision

On ten separate development worlds, mean horizon survival was 0.80%, 0.75%, 9.55%, 62.35% and 65.05% in budget order. Updated table coverage rose from 4.50% to 13.16% of all 23,760 entries, or 53.69% to 84.37% of entries encountered as legal. **The prespecified development plateau criterion failed** for all four measures over the last two increments. A small final difference in held-out survival alone cannot satisfy that rule.

Every budget started from zero and reused the prefix of its replicate's ordered training worlds. Exploration fell linearly from 1 to 0.05 over each full schedule. The longer budgets therefore include slower exploration decay. The study cannot separate those effects. Frozen evaluation used no exploration or updates. Results concern the no-shock 10 × 11 synthetic world, ten agents and 100 ticks. The experiment does not measure longer horizons, scarcity, alternative rewards or encoders. SL-040 requires an accepted encoding and compatibility decision before testing current-cell food or low-energy resolution.

## Runtime and retention

The frozen run used 1,401.55 wall seconds for collection and 32.09 seconds for analysis. CPU totals were 1,393.91 and 30.52 seconds respectively. Of 246.44 MB in the local study directory, compressed raw decisions account for 201.06 MB, the episode log 27.52 MB, checkpoints 14.22 MB and coverage, summaries and manifests the remainder. Units are decimal. Full audit and unchanged replay verification require the original study directory. A compact copy of checkpoints and summaries is enough for future frozen evaluation and review of the reported estimates. It cannot reconstruct every historic decision without rerunning the experiment.

## Reproduce and inspect

From a clean project root with the locked backend installed, use new output paths. The first command reruns the entire study. To inspect existing output, use the verification and report commands with the original data directory and a fresh report path.

```sh
uv run --project backend --no-sync python research/budget_run.py artifacts/sl039-repeat
uv run --project backend --no-sync python research/budget_analysis.py artifacts/sl039-repeat artifacts/sl039-repeat/analysis
uv run --project backend --no-sync python research/budget_verify.py artifacts/sl039-repeat
uv run --project backend --no-sync python research/budget_report.py artifacts/sl039-repeat artifacts/sl039-repeat/review
```

[Group counts](budget-results-v1/groups.csv) separate pooled numerators from means over defined cases. [Contrasts](budget-results-v1/contrasts.csv) use fractions for survival and rates, with differences in meals per start unscaled. [Replicates](budget-results-v1/replicates.csv) include checkpoint digests. [Costs](budget-results-v1/costs.csv) cover episodes, ticks, decisions, CPU and elapsed seconds and compressed record bytes by phase. [Exploratory meal histories](budget-results-v1/exploratory-meals.csv) count deaths and survivors by eating history. Read large seed columns as text.

The local study directory holds the full raw logs, coverage, per-case metadata, files and analysis. In `analysis/summary.json` each contrast identifies excluded cells by one-based replicate/world index into the manifest. An unavailable rate has a companion reason in `analysis/cases.csv`. Each compressed raw line contains a case header and ordered decision rows using the manifest columns and zero-based action index. Legal masks use bit i for action i. Coverage rows contain agent, state, action, legal visits, intended selections and updates. All counts, sampling assumptions and exclusions apply to this one frozen study.
