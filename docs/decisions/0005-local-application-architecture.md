# ADR 0005 — Local application architecture

- **Status** Stack direction for SL-002 accepted on 2026-12-02. Storage contract v1 and the local REST boundary accepted on 2026-12-07. The owner approved the SL-015 worker and interim limits on 2026-12-08.
- **Context** The plan needs a local web interface, bounded background execution, durable results and CPU-first headless runs.
- **Alternatives** Local modular monolith or separately deployed services. In-process threads or spawned worker processes. SQLite plus artifacts or a separate server database.
- **SL-002 decision** Use a local modular monolith with a Python core and FastAPI/Pydantic service, SQLite plus bounded files, and React/TypeScript/Vite with Canvas.
- **SL-015 decision** Use the [worker and stream design](#sl-015-worker-and-stream-design).
- **Consequences** One local service is simpler to distribute. SQLite writes need a clear ownership and batching plan. Spawn overhead, crash recovery and Windows compatibility need evidence. Public runtime hosting requires a new decision and threat review.

See [Architecture](../ARCHITECTURE.md), [Data model](../DATA_MODEL.md) and [Deployment](../DEPLOYMENT.md).

## SL-013 storage contract v1

Use SQLite and a managed artifact directory on the same local machine. Apply the initial schema in a transaction, record `PRAGMA user_version = 1`, enable foreign keys on every connection and reject unknown newer schemas. Use bound SQL parameters and server-generated opaque UUIDs. Store UTC timestamps and unsigned 64-bit seeds as decimal text.

| Table | Key and data |
| --- | --- |
| `experiments` | Opaque ID and increasing creation order. Immutable name, normalized versioned configuration JSON, SHA-256 configuration identity and creation timestamp. |
| `runs` | Opaque ID, creation order and experiment foreign key. Seed, mode, optional checkpoint ID, bounded provenance JSON, status, target ticks, nullable last committed tick, terminal reason and timestamps. |
| `metric_samples` | Composite key `(run_id, tick)`. Versioned metric JSON for committed nonnegative ticks. |
| `artifacts` | Opaque artifact ID, kind, managed relative key, byte count, SHA-256 and encoding version. A snapshot also identifies its run and tick. Use `-1` internally for the initial snapshot, which is separate from tick zero. |
| `checkpoints` | Separate opaque checkpoint ID and artifact reference. Store population, compatible versions and the validated checkpoint provenance. |

The snapshot codec is uncompressed UTF-8 JSON capped at 512 KiB per file. Checkpoints reuse the [8 MiB v1 checkpoint format](../DATA_MODEL.md#checkpoint-v1). Runtime paths are generated under the managed root. Reject files that resolve outside the root or through symlinks. Include the exact file length and digest in SQLite. Write to a sibling temporary file, flush it, and publish atomically before recording the artifact reference. Register completed checkpoints through a local operator workflow. Clients receive opaque IDs with population and version metadata.

Advance a run's progress in the same transaction as its metric record and optional snapshot reference. Enforce contiguous commits and conditional state transitions. A run starts queued. Its terminal result is immutable. Readers access committed rows and verify referenced artifact integrity before returning the data. Reconciliation reports missing, corrupt and orphan files. Orphans remain available for inspection. Worker supervision and abandoned-run recovery policy belong to SL-015.

SL-014 uses this repository through an application service. The HTTP boundary uses loopback Hosts, exact browser origin allowlists, a bounded checkpoint catalog, scoped keyset cursors, page sizes of 1–200 with a default of 50, and a 2 MiB serialized snapshot response ceiling. The local operator registers files and the browser submits only catalog IDs. Run creation persists a queued row. The routes and response schemas are checked into the repository before adding execution in SL-015.

## SL-015 worker and stream design

Accepted on 2026-12-08. These are interim guardrails. SL-021 will measure capacity for release.

| Control | Interim limit |
| --- | --- |
| Execution | One spawned CPU process at a time under a single local server per data directory. Claim queued jobs in creation order. |
| Queue | Keep the existing 32 queued runs and HTTP 429 `queue_full` response. The active run occupies a separate slot. |
| Runtime | Allow 10 minutes from worker launch. On timeout, stop and reap the worker and persist a failed status with the committed output. |
| Snapshots | Allow at most 256 snapshots per run, including the initial and final samples, at the existing 512 KiB artifact limit. Check `1 + ceil(targetTicks / snapshotEvery)` on admission and return HTTP 422 when it exceeds 256. This bounds the snapshot payload to 128 MiB per run. |
| WebSockets | Allow eight simultaneous subscribers across the server. Coalesce live updates to at most four per second per subscriber, with a bounded send deadline and a 1 MiB serialized frame ceiling. |

Reuse the synchronous episode driver, metric collector and repository. Keep persistence under the supervisor's control and bound how many uncommitted samples can move between it and the child. Enforce one supervisor per data directory before reconciliation or dispatch, and have the child exit if it loses its supervisor. A queued cancellation goes directly to `cancelled`. For an active run, handle cancellation between ticks. Serialize cancellation and finalization so the first accepted outcome wins and each run has one immutable terminal state. Stop work within a bounded grace period if the worker cannot reach a safe boundary. On startup, mark abandoned queued and running jobs failed and preserve their committed data. Reconcile artifact references and keep any orphan files for inspection.

Apply the existing loopback Host and Origin policy to WebSocket upgrades, using the corresponding HTTP scheme for the same-origin check. Send the current durable run status and the latest available committed snapshot on connection, then coalesce progress from durable state. Use REST for history. Disconnect consumers that exceed the send deadline without delaying run execution or other subscribers.

The [SL-012 pilot](../../research/PILOT_V1.md) measured one simulation process at a time and excluded process startup, serialization and storage. Cover those paths in Windows and Linux integration checks for admission saturation, queued and active cancellation, completion races, worker death, restart, reconnect and slow subscribers.
