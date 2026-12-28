# ADR 0011 · Extended training budgets and checkpoint compatibility

**Accepted by the owner on 2026-12-28 for SL-039.** The five-budget study still needs protocol approval.

[ADR 0003](0003-learning-and-checkpoints.md#sl-009-contract-v1) limits a completed schedule to 50 episodes. A 1,000-episode study with ten agents and 100 ticks requires one million planned agent-ticks. Its table dimensions stay fixed. The manifest and exploration schedule grow with episode count.

## Decision

Allow 1–1,000 distinct training roots under the existing limit of 5,000,000 planned agent-ticks per schedule. Keep the 20-episode default, 8 MiB file limit, disjoint seed groups and linear epsilon schedule. Preserve world, RNG, algorithm, encoding and reward v1. Each episode resets the world and policy streams and carries the same learner's tables forward.

Write and accept schema 1 for 1–50 episodes and schema 2 for 51–1,000. Both use the [same fields](../DATA_MODEL.md#checkpoint-v1). Reject inconsistent versions, incomplete schedules and malformed payloads. Store the validated file version in the catalog. No database migration or API shape change. Existing files remain usable as-is. Older builds cannot load extended schedules. Use an updated reader for v2 and keep a separate v1-compatible store when rolling back.

## Alternatives and consequences

Raising the v1 limit silently would leave old readers unable to interpret some v1 files. Chaining shorter runs could reset exploration or lose the full seed history. One versioned schedule preserves the full plan. A higher ceiling does not guarantee admission at larger populations or horizons. Checkpoints still represent completed schedules only. Interrupted training and resumable batches remain separate work under SL-044.
