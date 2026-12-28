# Handoff

## v1.1.0 · Decision Intelligence

The owner authorized the combined SL-036 and SL-037 release after verification. See [release checks](STATUS.md#v110-release-verification), [recording instructions](../docs/DEVELOPMENT.md#record-local-decisions) and [comparison controls](../docs/DEVELOPMENT.md#compare-decisions). Preserve the study-v1 branch, offline replay and DecisionTrace v1. Keep a verified schema 2 backup for rollback to v1.0.0. Future public changes require separate approval.
## SL-038 · Local food audit

Branch `codex/sl-038-food-audit` from main `47640ab` contains the [protocol](../research/FOOD_PROTOCOL_V1.md), [results](../research/FOOD_RESULTS_V1.md) and [verification](STATUS.md#sl-038-food-audit). Preserve local raw output in `artifacts/food-v1`. Frozen agents missed every Harvest and Buy opportunity. Eat was never legal. The selected historical replay is separate.

## SL-039 · Learning Dynamics v1.2.0

The owner approved [protocol revision 2](../research/TRAINING_BUDGET_PROTOCOL_V1.md). The [results](../research/TRAINING_BUDGET_RESULTS_V1.md), [offline charts](../research/budget-results-v1/index.html) and [verification](STATUS.md#sl-039-study-verification) cover all five budgets. The [release archive](https://github.com/ossmanGR45/SwarmLab-OSS/releases/download/v1.2.0/SL-039-review.zip) includes all 100 checkpoints. Raw decisions and episode logs were removed after verification. Regenerate them with the study runner for a full audit. Reserve all 30 evaluation roots for historical comparisons. The training default remains 20 episodes.

## Next task

[SL-040](BACKLOG.md#sl-040--observation-encoding-experiment) needs owner acceptance of encoding and checkpoint compatibility decisions. Propose separate current-cell and energy experiments. Consider a fixed 500-episode comparison budget, subject to protocol approval. Use fresh evaluation roots.
