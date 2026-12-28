# SL-038 · Where the frozen agents missed meals

At tick 100, **0 of 100 frozen agents survived** across ten development worlds. The heuristic kept 99 alive. Frozen agents never acquired food. In 52 of the 100 agent lives Harvest became legal at least once, yet the policy passed up every opportunity. The remaining 48 never had a legal Harvest decision.

| Policy | Alive at 100 | Mean share alive over 100 ticks | Living decisions | Agents that ate |
| --- | ---: | ---: | ---: | ---: |
| Frozen trained | 0/100 | 58.43% | 5,943 | 0 |
| Frozen zero | 0/100 | 33.00% | 3,400 | 0 |
| Heuristic | 99/100 | 99.65% | 9,966 | 99 |
| Random | 0/100 | 45.63% | 4,663 | 57 |

Frozen minus heuristic was −99 percentage points at the horizon (95% paired bootstrap interval −100 to −97) and −41.22 points on average (−42.22 to −40.09). All ten pairs completed. The [prespecified](FOOD_PROTOCOL_V1.md) primary Eat choice contrast is **undefined in all ten pairs**. Frozen agents never had a legal Eat decision, so there is no estimate or interval. We cannot infer what they would have done with food.

## From access to meals

Rates pool decisions. One agent standing on a stocked patch can contribute many opportunities. Each execution transferred one unit. A dash means no legal opportunities for the choice rate or no choices for the execution rate.

| Policy | Action | Agents with access | Choices / legal | Executions / choices | Conflicts |
| --- | --- | ---: | ---: | ---: | ---: |
| Frozen | Harvest | 52 | 0/574 (0%) | 0/0 (—) | 0 |
| Frozen | Eat | 0 | 0/0 (—) | 0/0 (—) | 0 |
| Zero | Harvest | 92 | 0/1,167 (0%) | 0/0 (—) | 0 |
| Zero | Eat | 0 | 0/0 (—) | 0/0 (—) | 0 |
| Heuristic | Harvest | 95 | 1,043/7,353 (14.2%) | 1,003/1,043 (96.2%) | 40 |
| Heuristic | Eat | 99 | 747/7,463 (10.0%) | 747/747 (100%) | 0 |
| Random | Harvest | 96 | 143/1,005 (14.2%) | 143/143 (100%) | 0 |
| Random | Eat | 68 | 124/895 (13.9%) | 124/124 (100%) | 0 |

The random policy illustrates why a high conditional Eat rate alone is insufficient. It had much less sustained access and every agent eventually died, including the 57 that ate. Earlier deaths also shorten the window for observing opportunities.

[Per-seed counts and rates](food-v1.csv) include every policy and separate training rows. Access and users count distinct agents within each episode. Here is the frozen breakdown. Every row had zero survivors at 100, zero Harvest choices and zero meals.

| Root | Mean survival | Agents with Harvest access | Legal Harvest decisions |
| --- | ---: | ---: | ---: |
| 38001 | 59.7% | 5 | 19 |
| 38002 | 59.0% | 5 | 12 |
| 38003 | 59.1% | 6 | 79 |
| 38004 | 57.0% | 4 | 4 |
| 38005 | 56.2% | 6 | 77 |
| 38006 | 59.4% | 5 | 106 |
| 38007 | 59.3% | 5 | 75 |
| 38008 | 58.2% | 5 | 76 |
| 38009 | 59.0% | 6 | 106 |
| 38010 | 57.4% | 5 | 20 |

## What outranked Harvest?

Exploratory inspection of final values found **570 strict losses and four ties** for Harvest. Rest won 256 times, Wait 188, movement 122 and Work eight. Buy was also available 72 times and never chosen (35 strict losses and 37 ties). Contention explains none of the frozen misses. It blocked 40 heuristic harvests.

During the original 20 training episodes, exploration was enabled. Agents executed 122 harvests and 111 meals. Across 9,530 updates, 985 of 1,789 distinct legal agent–row–action combinations received updates. Among the 574 frozen Harvest opportunities, 517 referenced a previously updated Harvest entry, 45 referenced one previously legal but never selected, and 12 had no prior legal visit. Harvest had positive value in 477 cases. Simply filling untouched entries would leave most of these decisions unexplained.

A zero can be an untouched initial value, a legal action passed over every time, or the result of an update whose target and prior value were both zero. The [zero-target test](test_food_audit.py) demonstrates the last case. No updated entry finished at zero in this training run. The frozen table by itself lacks the history needed to distinguish these cases.

Two hypotheses merit separate tests. Of 93 distinct frozen agent–row pairs, 32 represented both stocked and empty current cells. Also, 5,843 of 5,943 frozen decisions earned positive immediate total reward while energy fell. Neither observation establishes causation. Preserve the current encoding and reward for an independently replicated, approved SL-039 budget test. Test local food encoding separately in SL-040 and consider a separate reward study. Longer training has no demonstrated benefit here.

## Reproduction and limits

The [protocol](FOOD_PROTOCOL_V1.md) was committed at `e9ed514` before data collection. From a clean checkout with the [locked backend environment](../docs/DEVELOPMENT.md#toolchain), use fresh output paths.

```sh
uv run --project backend --no-sync python research/food_audit.py artifacts/food-v1
uv run --project backend --no-sync python research/food_summary.py artifacts/food-v1 artifacts/food-v1.csv
```

The manifest embeds the original SL-020 plan for provenance. Only its world, agent and training settings drive this audit. Development roots 38001–38010 use no shocks. Each contrast resets the analysis RNG to 38000 for 10,000 paired resamples. The 30 historical worlds and the [selected Agent 6 example](../docs/demo/README.md) contributed no observations. Intervals describe development-world variation conditional on one checkpoint. Agent lives within worlds interact.

Local output includes compressed decision histories, a manifest and sparse training coverage. Missing coverage keys have zero legal visits, selections, updates and value. The [verification record](../planning/STATUS.md#sl-038-food-audit) gives the measured costs and parity checks.
