# ADR 0003 — Learning and checkpoints

- **Status** Policy interface v1 and tabular Q-learning v1 accepted for SL-007 and SL-008 on 2026-12-03. Checkpoint and episode contract v1 accepted for SL-009 on 2026-12-05.
- **Context** The MVP studies learning on a CPU budget and needs auditable, safe replay of policy state across experiments.
- **Alternatives** Independent or shared tabular policies. Dense or sparse tables. Human-readable numeric JSON or a bounded numeric array file plus manifest.
- **SL-007 decision** Use the shared [policy interface v1](../AI_DESIGN.md#policy-interface-v1) with immutable typed observations and ordered legal masks. Preserve intended and executed actions and deliver nonterminal transitions with the next actual decision input. Use seeded episode resets and data-only learned-state hooks.
- **SL-008 decision** Use independent zero-initialized dense float32 tables, [encoding v1](../AI_DESIGN.md#q-encoding-v1), and [reward v1](../AI_DESIGN.md#reward-v1-per-acting-tick). Use masked epsilon-greedy decisions with seeded per-agent exploration, stable action-order ties, and terminal targets without bootstrap.
- **SL-009 decision** Use the [checkpoint and episode contract v1](#sl-009-contract-v1).
- **Consequences** Table memory scales by population. A checkpoint requires the same population and stable agent IDs for use in another run. Frozen evaluation preserves table bytes and records the agent-to-table mapping. Nonstationarity and partial observability limit conclusions.

## SL-009 contract v1

[ADR 0011](0011-extended-training.md) extends the schedule limit with checkpoint schema 2. The original schema 1 remains valid.

Store one uncompressed UTF-8 JSON file capped at 8 MiB. Include checkpoint schema `1`, the normalized training scenario and Q-learning parameters, world ruleset and RNG versions, algorithm, encoding and reward versions, ordered action IDs, the episode seed manifest and epsilon schedule, completed episode count, and software and environment provenance. Store the Q payload as standard base64 without whitespace, with its SHA-256 digest, explicit little-endian float32 dtype, and shape `[population, 216, 11]` in row-major order. The first axis maps directly to ascending stable agent IDs starting at zero. At 500 agents, the payload is 4,752,000 decoded bytes.

Bound the file read before parsing. Check schema and version compatibility, manifest fields, action order, exact population and shape, base64 validity, decoded length, digest and finite values before installing any tables. A checkpoint can be used in a different evaluation scenario under the same compatible versions and with the same agent ID mapping. Publish a checkpoint for a completed training schedule by flushing a sibling temporary file and atomically renaming it. Exact continuation within an interrupted episode is outside v1.

Use an explicit ordered manifest of 1–50 distinct unsigned 64-bit episode roots, serialized as decimal strings. For each root, construct a fresh world and reset the policy RNG streams while carrying forward learned tables by agent ID. Default to 20 episodes with linear epsilon from 1.0 in the first episode to 0.05 in the last. A single episode uses the starting epsilon. Limit the planned training workload to 5,000,000 agent-ticks (`episodes × population × ticks`) using the configured horizon. The limit is subject to later profiling.

Reject overlap between training, tuning and held-out root sets supplied in the manifest. Pair held-out roots and scenario settings across frozen Q-learning and baseline policies so initialization and scheduler seeds match. Load a fresh frozen learner for each evaluation episode with epsilon zero and learning disabled. Verify the same actions after reload and compare table bytes before and after evaluation. Start online adaptation from a separate checkpoint copy, label it explicitly, and record its roots and exploration settings separately from frozen evaluation. Declare the held-out roots in the manifest so adaptation rejects them. With an empty held-out group, the experiment caller tracks separation for roots chosen after training.
