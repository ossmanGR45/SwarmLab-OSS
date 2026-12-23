# SL-028 seasonal regrowth results

Sixty headless Rule-based runs completed all 200 ticks. The 30 seed pairs matched their initial state digests. Each pair compares the v2 constant rate to the v2 seasonal treatment, with the same policy and starting conditions. The study uses a fixed synthetic scenario. [Prespecified protocol](SEASONAL_PROTOCOL_V2.md) · [World ruleset v2](../docs/decisions/0007-seasonal-regrowth.md)

## Exposure and behavior

| Measure | Mean paired difference, seasonal minus constant | Observed range |
| --- | ---: | ---: |
| Total food regenerated per run | −3.467 units | −16 to +7 |
| Mean west regional stock total per tick | +0.012 units | −0.385 to +1.455 |
| Mean east regional stock total per tick | −2.630 units | −4.710 to +0.260 |
| Decisions with food in the current or a cardinal neighboring cell | −0.180 percentage points | −1.550 to 0 |
| Executed one-cell moves per 100 decisions | +0.046 moves | 0 to +0.425 |
| Low-energy decisions without an Eat action | +0.079 percentage points | −8.165 to +4.064 |

Local food availability changed in 10 pairs, and travel and the missed-meal proxy each changed in six pairs. As a descriptive check by phase, mean total stock during the east region’s lean phases fell by 5.204 food units relative to the same ticks in the control. In the west’s lean phases it fell by 1.063 units. The paired ranges describe variation across roots in this scenario.

## Survival

Mean horizon survival was **97.5%** in each condition, with **75% to 100%** across seeds and a paired difference of **0 percentage points on every seed**. The measured differences in food exposure and movement were small, and their presence did not imply a change in survival at the chosen horizon. The missed-meal metric is a behavioral proxy based on the heuristic's energy threshold.

## Reproduce

Run the [operator command](../docs/DEVELOPMENT.md#run-the-seasonal-regrowth-study) with a fresh output path. The runner emits the seeds and provenance, raw decision-tick totals, paired mechanism summaries and survival. Review mechanism evidence first. The measures describe this particular synthetic map size, population, policy, seasonal profile and observation period.
