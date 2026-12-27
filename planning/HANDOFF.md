# Handoff

## SL-036 complete locally

See [verification](STATUS.md#sl-036-local-verification) and [recording instructions](../docs/DEVELOPMENT.md#record-local-decisions). Use a separate data directory when testing alongside v1.0.0. Opening an existing store upgrades it to schema 3. Keep a pre-upgrade backup for rollback. Preserve the study-v1 branch and offline replay.

## Next task

[SL-037](BACKLOG.md#sl-037--synchronized-decision-comparison) depends on SL-019 and SL-036. Reuse the decision inspector. Distinguish the first observed difference from a proven first divergence when recordings have gaps. Public push, merge and release require separate approval.
