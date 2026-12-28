# Data model and artifact handling

SwarmLab uses SQLite metadata and measurements plus bounded artifact files. [ADR 0003](decisions/0003-learning-and-checkpoints.md) records the checkpoint format, and [ADR 0005](decisions/0005-local-application-architecture.md#sl-013-storage-contract-v1) records persistence v1.

| Entity | Logical fields and constraints |
| --- | --- |
| Experiment | Unique opaque ID, name, normalized versioned configuration, ruleset version, content hash and creation time. Runs retain this immutable revision. |
| Run | ID, experiment foreign key, mode, seed and derivation version, policy version, optional input checkpoint ID, status, cancellation flag, timestamps, last committed tick, terminal reason and provenance reference. |
| Metric sample | Run ID and tick key. Schema version, survival counts, scalar measurements, units and undefined reasons as appropriate. Store initial observation separately from tick 0. |
| Ledger | Versioned domain transfers of food and credits from the [ledger schema](#domain-ledger-v1). Persist raw entries only via a bounded artifact option if needed. |
| Artifact | ID, run ID, kind, relative key, schema version, byte size, content hash, optional inclusive tick span and committed publication timestamp. |
| Checkpoint reference | Opaque checkpoint ID, artifact ID, algorithm/encoding/action versions, configuration hash, compatibility bounds, training provenance and episode index. |

Persist normalized configuration, event schedule, seed provenance, dependency and code identity per run. Use integer ticks and currency. Use UTC timestamps for metadata. Persist seed as a decimal string and mark undefined metric values explicitly. Declare units with the metrics schema. Index by experiment ID and creation order, run status and per-run tick. SQLite foreign keys and uniqueness constraints should be enabled and tested. Use bound parameters.

## Domain ledger v1

Each immutable entry moves a positive integer amount of one commodity from one account to another. Debiting the source and crediting the destination by the same amount balances the transfer. Buy and sell each emit a food entry followed by a credits entry in the same committed tick batch.

| Field | Domain contract |
| --- | --- |
| `tick` | Zero-based tick index. Opening balances use `None` and precede tick 0. |
| `reason` | Executed action ID, or `initialization`, `regeneration` or `death`. |
| `commodity` and `amount` | `food` in whole units or `credits` in whole credits. Amount is positive. |
| `source` and `destination` | Each account has a `kind` and, for `agent` or `patch`, a key. Agent keys are stable integer IDs. Patch keys are zero-based `(x, y)` coordinates. |

`market` holds food and `treasury` holds credits. `initialization` and `regeneration` are sources, with `regeneration` supplying food only. `consumption` and `spoilage` are food sinks. Death sends credits to the treasury and food to spoilage. Zero-value transfers are omitted. Opening entries come from `Simulation.initial_ledger`, and committed tick entries come from `TickResult.ledger`. Replay them in order to recover the physical account balances. The domain schema version is `1`. Storage encoding and retention remain SL-013 work.

## Metric samples v1

`TickMetrics` carries schema and reward versions, zero-based tick, active event IDs, volume in food and gross credits, regenerated food units, cohort wealth in credits and Gini on a 0–1 scale. Each ratio carries `value`, `numerator`, `denominator` and `undefined_reason`. Whole values use integers. A large median ending in a half uses exact decimal text when a float would lose that half. A ratio beyond float range uses exact `numerator/denominator` text. `reward_components` records named running totals in reward units and their observation counts. The separate coverage record carries actual tick and snapshot counts, terminal reason, horizon survival, resource efficiency and the recovery baseline size and threshold. Associate coverage and snapshots with the same run configuration, seed, code and policy provenance. See [metric contract v1](EXPERIMENT_PROTOCOL.md#metric-contract-v1).

World ruleset v2 adds a `regrowth` object to committed samples for local food exposure, executed movement, low-energy decisions without eating, and regional pre-decision patch stock. V1 sample records keep their original fields. V2 CSV exports add `regrowth.*` columns; JSON exports include the same object. [REST fields](API.md#seasonal-runs)

## Checkpoint v1

`swarmlab.simulation.checkpoints` reads and writes uncompressed UTF-8 JSON files capped at 8 MiB. All listed fields are required. Duplicate keys and unknown fields are rejected.

| Field | V1 encoding |
| --- | --- |
| `schema_version`, `versions` | Schema integer `1` and version integers for `world_ruleset`, `rng`, `algorithm`, `encoding` and `reward`. The action order is versioned with the world ruleset. |
| `action_ids` | The ordered list of v1 action IDs. |
| `scenario`, `learning` | Grid `width`, `height` and normalized `agents` configuration. Learning records `alpha`, `gamma` and starting `epsilon`. |
| `seeds`, `epsilon_end`, `epsilon_schedule`, `completed_episodes` | Ordered `training`, `tuning` and `held_out` lists of unsigned 64-bit decimal strings. Schedule values align with the training list and the completed episode count equals its length. |
| `provenance` | SwarmLab and Python versions, OS, machine architecture and processor. Optional source revision and dependency lock SHA-256 use `null` when unavailable. |
| `tables` | `dtype` is `<f4`. `shape` is `[population, 216, 11]`. `base64` encodes raw row-major little-endian float32 bytes. `sha256` is the lowercase hexadecimal digest of the decoded payload. |

The first table index is the stable agent ID. Loading validates the exact decoded length, digest, and finite values before any policy uses the payload. A compatible scenario has the same population and versions. The file is flushed and atomically published in its destination directory. The checkpoint represents completion of the training schedule. See the [episode contract](decisions/0003-learning-and-checkpoints.md#sl-009-contract-v1).

## Checkpoint v2

[ADR 0011](decisions/0011-extended-training.md) keeps the v1 fields and payload. The codec derives the required integer `schema_version` from the number of distinct training roots. Counts 1–50 require 1 and counts 51–1,000 require 2. Reject any mismatch. Both versions enforce 5,000,000 planned agent-ticks per schedule and 8 MiB per file. The catalog reports the validated schema under `versions.schema`. No stored file or database migration is required. Older readers support only schema 1. The legacy Python constant `CHECKPOINT_SCHEMA_VERSION` remains 1. Use `plan.checkpoint_schema` for individual files.

## SQLite repository v1

The v1 store migrates through v2 to v3.

`Repository(data_dir)` creates `swarmlab.sqlite3` and a managed `files` directory. Fresh databases migrate to schema v3. An existing v1 store receives a library identity and catalog state for each immutable experiment, with its original experiment and run IDs preserved. Runs still reference the exact configuration they used. The repository rejects a newer unknown schema. Per-connection foreign keys and serialized write transactions protect references and progress. The data directory comes from `SWARMLAB_DATA_DIR`, Windows `%LOCALAPPDATA%/SwarmLab`, or `$XDG_DATA_HOME/swarmlab` with `~/.local/share/swarmlab` as fallback. Set the environment variable explicitly when CLI and server should share a custom directory.

Experiment IDs, run IDs, catalog checkpoint IDs and artifact IDs are separate opaque UUIDs rendered as 32 lowercase hexadecimal characters. Experiment revisions are immutable. An edit changes the active library head in one transaction. Archived entries keep every revision and run. New-run admission checks that the requested revision is still active. A run-only policy revision carries the effective policy. Its configuration digest covers normalized UTF-8 JSON with sorted object keys and reduced event fractions. Run rows retain mode, seed, provenance, checkpoint when applicable, horizon, status and last committed tick. An admission transaction caps queued runs at 32. Run progress and its metric and snapshot references commit together. The initial snapshot has internal key `-1` and external `tick: null`.

The snapshot JSON has `schemaVersion`, `tick`, `completedTicks` and `state`. Background runs can also record optional `agentActions` for agents that acted on the sampled tick. Each includes an agent ID, the executed action ID and the measured sum of reward components. Initial snapshots and snapshots written before SL-017 can omit the list. Each snapshot is capped at 512 KiB. In the same transaction that advances progress, the repository checks the 256-snapshot count cap before publishing a new file. This bounds snapshot payloads to 128 MiB per run. Checkpoint files are validated against the existing 8 MiB codec. The artifact store writes generated relative keys of the form `snapshot/<id>.json` or `checkpoint/<id>.json`, rejects symlinks and verifies length and SHA-256 on reads. An operator can use the following commands against the same directory as the server.

```powershell
uv run --project backend --no-sync python -m swarmlab.storage --data-dir artifacts/local import-checkpoint artifacts/sl-009/training.json
uv run --project backend --no-sync python -m swarmlab.storage --data-dir artifacts/local reconcile
```

Reconciliation reports missing, corrupt and orphan files, including interrupted temporary writes, and keeps them for inspection. It returns exit code 1 if issues are present. For a consistent copy, stop writers and use the offline `backup` and `restore` commands. They verify copied records before use. [Backup, restore and upgrade](DEPLOYMENT.md#back-up-restore-and-upgrade)

Before first opening an existing v1 or v2 store with SQLite schema v3, stop writers and make a verified copy of the original database and artifact directory together. Validate the migration on a separate copy. For rollback, use the original store or a fresh restoration of its pre-upgrade copy with the older release.

V2 experiments store the explicit `worldRulesetVersion` and Boolean `seasonalRegrowth` in existing configuration JSON. Both are covered by the configuration digest. V1 rows and snapshot files retain their format. The database layout is the same for both versions.

## DecisionTrace v1 and SQLite v3

The additive migration creates `decision_traces` and `decision_frames`. Historical runs have no trace row. Run admission stores the selection and a checksum. A frame contains the selected living agents keyed by decimal ID. Each record pairs the actual policy observation and ordered mask with the resolved action, conflict, reward components and settled outcome. A frozen row is read from the unchanged table. The pure heuristic selector supplies the rule ID. The random stream is never sampled twice.

Each scheduled tick and its metadata commit with the metric. When smaller, zlib replaces raw JSON. The stored size is bounded by the uncompressed size. Frame checksums cover the version, run, tick, uncompressed length and stored payload. Decompression is bounded. Backup, restore and reconciliation audit checksums, tick order, totals and the last recorded tick. Missing or damaged evidence never triggers a replay to guess the result.

Confirmed deletion on a terminal run removes frame rows and resets the plan and counters, retaining a deletion marker. SQLite may reuse freed pages. Backups made earlier retain the evidence. The original exports, checkpoint codec, run hash and world snapshots are unchanged. [Decision](decisions/0009-decision-traces.md)

## Publication and recovery

1. Admit and transition runs through transactions. Conditional updates enforce a single terminal write. Persist the queued row before notifying the worker.
2. Write large outputs through temporary files inside the configured artifact root. Validate byte budget, flush and publish with an atomic rename on the same volume. Publish the SQLite reference only after file availability. Each published artifact has an immutable key.
3. Publish tick progress in the same database transaction as its corresponding measurement and any available snapshot reference. Readers treat rows and references as the publication source. Orphan files can arise if a process stops after rename. Reconcile safely on startup and report missing or corrupt referenced objects without exposing paths. Cleanup that deletes files requires the applicable owner authorization.
4. On startup, mark abandoned queued and running jobs failed with `server_restarted`. Keep committed partial results labeled with their terminal state. The final tick and completed status publish in the same transaction. Cancellation changes queued or running status to `cancelled` in a competing transaction and keeps the last committed tick. On reconnect viewers read the latest committed snapshot.

SL-013 stores one bounded JSON file per sampled snapshot. Artifact retention and compression remain later work. See [Threat model](THREAT_MODEL.md) and [API](API.md).

## Run export v1

The JSON document contains `schemaVersion`, `revision`, `run`, `experiment`, `checkpoint`, `coverage` and `metrics`. The run and experiment objects reuse their REST shapes, including the configuration hash, normalized scenario and event schedule, seed text, mode, checkpoint ID and epsilon where applicable, versions, and stored provenance. `checkpoint` contains catalog metadata including the table digest for a learned run and `null` for a baseline. The metric array uses the REST metric shape in ascending zero-based tick order. Undefined measurements retain their `null`, denominators and reasons. Older measurements may have `survivorWealth: null`.

| Coverage field | Meaning |
| --- | --- |
| `targetTicks` | Configured horizon in ticks. |
| `observedTicks` | Number of committed measurements in the capture. |
| `firstTick`, `lastTick` | Bounds of that series, both `null` if empty. |
| `snapshotCount` | Committed snapshot references, including the initial snapshot when present. |
| `partial` | The run is unfinished, failed, cancelled or ended short of its horizon. Check `run.status` and `run.terminalReason` for the outcome. |

The UTF-8 CSV uses one header and a `rowType=manifest` record followed by one `rowType=metric` record per committed tick. Every row has `runId`. The manifest stores `schemaVersion` and `revision` directly and `run`, `experiment`, `checkpoint` and `coverage` as JSON cells when present. Metric rows use `metricSchemaVersion`, scalar measurement columns and dotted names such as `meanEnergy.value` and `meanEnergy.undefinedReason`. `rewardComponents` and `activeEventIds` are JSON cells. Empty cells represent null or fields that do not apply to that row. For older metrics, an empty `survivorWealth.count` indicates the survivor wealth record was absent. A zero count is a measured empty living cohort.

CSV writes numeric values as decimal text and preserves exact decimal or fraction strings from the metric schema. It prefixes an apostrophe to text fields that start with a formula trigger, an apostrophe, a tab or a line break, including formula triggers after leading whitespace. Typed numeric fields keep their sign. A programmatic CSV reader can remove one protective leading apostrophe before interpreting those text cells. Use the JSON export for native types and to avoid spreadsheet rounding of wide values.
