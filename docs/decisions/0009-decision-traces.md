# ADR 0009 · Local DecisionTrace v1

Accepted by the owner for SL-036. Capture is off by default. A run may select up to 50 distinct zero-based agent IDs and a strided inclusive tick window with at most 10,000 possible decisions. Rule-based, uniform random and frozen Q-learning are supported. Adaptive runs need a future contract for evolving values.

Record the decision input and mask at selection, then match committed outcomes and reward components by stable ID. Never draw a second action. Keep tracing outside experiment identity, RNG, snapshots, export v1 and the live stream. Use the same inspector in Laboratory and Results. Old runs have no inferred evidence.

Keep versioned, checksummed tick batches in SQLite with the committed metric. Stop recording before exceeding 16 MiB of decision payload per run and show incomplete coverage. Preserve committed prefixes on cancellation or restart. Retain until the user confirms deletion on a terminal run. Backups preserve traces. Surface actual usage in Settings. Profile a representative local run against a target of less than 15% overhead. Full world duplication and adaptive capture are out of scope.
