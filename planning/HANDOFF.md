# Handoff

## v1.1.0 · Decision Intelligence

The owner authorized the combined SL-036 and SL-037 release after verification. See [release checks](STATUS.md#v110-release-verification), [recording instructions](../docs/DEVELOPMENT.md#record-local-decisions) and [comparison controls](../docs/DEVELOPMENT.md#compare-decisions). Preserve the study-v1 branch, offline replay and DecisionTrace v1. Keep a verified schema 2 backup for rollback to v1.0.0. Future public changes require separate approval.
## SL-038 · Local food audit

Branch `codex/sl-038-food-audit` from main `47640ab` contains the [protocol](../research/FOOD_PROTOCOL_V1.md), [results](../research/FOOD_RESULTS_V1.md) and [verification](STATUS.md#sl-038-food-audit). Preserve local raw output in `artifacts/food-v1`. Frozen agents missed every Harvest and Buy opportunity. Eat was never legal. The selected historical replay is separate.

## Next task

[SL-039](BACKLOG.md#sl-039--training-budget-experiment) requires owner approval of a study protocol before training. Specify independent replicates, budgets, exploration, resource limits and fresh evaluation seeds. Keep rewards and encoding fixed. Public pushes and merges require separate approval.
