# Handoff

## SL-036 complete locally

See [verification](STATUS.md#sl-036-local-verification) and [recording instructions](../docs/DEVELOPMENT.md#record-local-decisions). Use a separate data directory when testing alongside v1.0.0. Opening an existing store upgrades it to schema 3. Keep a pre-upgrade backup for rollback. Preserve the study-v1 branch and offline replay.

## SL-037 complete locally

The [comparison workspace](../docs/DEVELOPMENT.md#compare-decisions) and atomic head-to-head launcher are on `codex/sl-037-decision-comparison` based on `4ec8c1a`. See [verification](STATUS.md#sl-037-local-verification) and [coverage rules](../docs/EXPERIMENT_PROTOCOL.md#decision-comparison). Preserve DecisionTrace v1. The local branch includes SL-036. Public push, merge and release require separate approval.

## Next task

[SL-038](BACKLOG.md#sl-038--audit-missed-food-opportunities) depends on SL-020 and SL-034. Prespecify diagnostics before collecting new evidence. Keep the 30 historical seeds separate from development evidence and distinguish the Agent 6 example from population results.
