# Handoff

## v1.1.0 · Decision Intelligence

The owner authorized the combined SL-036 and SL-037 release after verification. See [release checks](STATUS.md#v110-release-verification), [recording instructions](../docs/DEVELOPMENT.md#record-local-decisions) and [comparison controls](../docs/DEVELOPMENT.md#compare-decisions). Preserve the study-v1 branch, offline replay and DecisionTrace v1. Keep a verified schema 2 backup for rollback to v1.0.0. Future public changes require separate approval.
## SL-038 · Local food audit

Branch `codex/sl-038-food-audit` from main `47640ab` contains the [protocol](../research/FOOD_PROTOCOL_V1.md), [results](../research/FOOD_RESULTS_V1.md) and [verification](STATUS.md#sl-038-food-audit). Preserve local raw output in `artifacts/food-v1`. Frozen agents missed every Harvest and Buy opportunity. Eat was never legal. The selected historical replay is separate.

## Next task

[SL-039](BACKLOG.md#sl-039--training-budget-experiment) requires owner approval of a study protocol before training. Specify independent replicates, budgets, exploration, resource limits and fresh evaluation seeds. Keep rewards and encoding fixed. Public pushes and merges require separate approval.

## SL-039 protocol review

[Draft v1](../research/TRAINING_BUDGET_PROTOCOL_V1.md) is ready for owner review on `codex/sl-039-protocol` from `0869189`. Training and evaluation have not started. Confirm the 20/35/50 schedules with linear exploration decay, 20 replicates, 30 evaluation worlds and proposed analysis before implementation. See [draft checks](STATUS.md#sl-039-protocol-draft).
