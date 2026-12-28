# API and streaming contract

The [master plan](MASTER_PLAN.md) defines the local API lifecycle. The versioned [OpenAPI contract](openapi.json) captures the REST routes. The WebSocket contract is documented below.

## REST routes

| Method and path | Input, output and status |
| --- | --- |
| `POST /api/experiments` | `name` and nested `config` → immutable experiment representation, 201. |
| `GET /api/experiments` | `cursor`, `limit`, optional name filter `q` and `archived` → library head summaries and next cursor, 200. |
| `GET /api/experiments/{id}` | Revision ID → configuration, library state, head ID and run availability, 200. |
| `PUT /api/experiments/{id}` | Active revision ID and validated experiment body → a new current revision, 201. |
| `DELETE /api/experiments/{id}` | Removes an active library entry when it has no runs, 204. |
| `POST /api/experiments/{id}/archive` | Hides an active entry from the active catalog and retains its history, 204. |
| `GET /api/experiments/{id}/runs` | Paginated run summaries across the entry's revisions, 200. |
| `POST /api/experiments/{id}/runs` | `mode`, optional existing `policy`, `checkpointId` and adaptation `epsilon` when applicable → durable queued run, 202. |
| `GET /api/runs` | `cursor`, `limit`, and optional experiment name filter `q` → newest-first named run catalog, 200. Includes archived and historical runs. |
| `GET /api/runs/{id}/catalog-entry` | Run ID → display name, run number, policy, seed, state, and creation time, 200. |
| `GET /api/runs/{id}` | Run ID → durable status, last committed tick, target ticks and terminal reason, 200. |
| `POST /api/runs/{id}/cancel` | Run ID and empty body → durable run summary, 200. Repeating the request returns the existing terminal run. |
| `GET /api/settings/limits` | Effective server resource limits in seconds, bytes and counts, 200. |
| `GET /api/checkpoints` | `cursor`, `limit` → checkpoint IDs and compatibility metadata, 200. |
| `GET /api/runs/{id}/metrics` | `cursor`, `limit` → committed measurements, 200. |
| `GET /api/runs/{id}/results` | Run ID → capture of identity, configuration, provenance and coverage, 200. Read the captured tick range using the metrics route. |
| `GET /api/runs/{id}/snapshots` | `cursor`, `limit` → committed sampled states, 200. |
| `POST /api/comparisons` | `referenceRunIds`, `candidateRunIds`, `metric` and optional `tick` → aligned run series, coverage and seed pairs, 200. |
| `GET /api/runs/{id}/export` | Required `format=csv` or `format=json`, optional `revision` → downloadable committed results, 200. |
| `GET /api/runs/{id}/trace` | Optional zero-based `tick`. One decision batch and coverage, 200. |
| `DELETE /api/runs/{id}/trace` | Remove only this terminal run’s decision recording, 204. Active or queued runs return 409. |
| `GET /api/settings/traces` | Recording count, uncompressed and stored payload bytes, and per-run limits, 200. |

## Decision comparison v1

| Route | Contract |
| --- | --- |
| `POST /api/experiments/{id}/head-to-head` | One saved configuration, two policy choices and one required trace plan. Both queue entries commit together. Returns 202 with reference and candidate run IDs. |
| `POST /api/comparisons/decisions` | Pass the pair of IDs returned above or two distinct saved run IDs in the same shape. Returns 200 with a versioned difference index. Active runs return 409. |
| `GET /api/runs/{id}/snapshot-at?tick=12` | Returns 200 with `snapshot` holding the last committed map at or before the tick, including the initial map if applicable, or null. |

Example launch body for Village

```json
{"reference":{"policy":"heuristic"},"candidate":{"policy":"random"},"trace":{"agents":[0,1,2,3,4,5,6,7,8,9],"start":0,"end":99,"stride":1}}
```

Use `q_learning` with a registered `checkpointId` for frozen evaluation. The index contains `sharedTicks`, `compared` agent pairs, field names in `mismatches`, and `differences` ordered by tick then agent with one or more kinds. `complete` describes full population coverage through equal completed horizons. `verifiedFirst` qualifies only the earliest intended action difference. See [coverage rules](EXPERIMENT_PROTOCOL.md#decision-comparison). Retrieve details on demand with the existing trace route. Deletion makes future reads unavailable. No comparison is persisted.

## DecisionTrace v1

Omit `trace` to disable capture. For a baseline run with Agent 8 selected on ticks 51 and 52, post the following body to the experiment runs route.

```json
{"mode":"baseline_evaluation","trace":{"schemaVersion":1,"agents":[8],"start":51,"end":52,"stride":1}}
```

Select 1–50 distinct, zero-based IDs. The window is inclusive and steps from `start` by `stride`. The product of selected agents and scheduled ticks may not exceed 10,000. An invalid field returns 422. An incompatible plan, including adaptation or an ID outside the population, returns 409 without creating a run.

Trace reads default to the latest recorded tick. `state` is `unavailable` for untraced and historical runs, `deleted` after removal, `recorded` for an enabled plan or `limited` at the payload cap. A recorded plan includes `records`, uncompressed `bytes` and nullable `lastTick`. Missing `decisions` indicates no batch for that tick. An empty decisions object denotes a recorded tick with no living selected agents. The legal action list pairs action IDs with frozen values or null for baselines. Damaged evidence returns 503. The trace never changes stream or export v1 payloads.

## Shapes and errors

- Write bodies use camelCase and reject unknown fields. `config.seed` is required canonical unsigned 64-bit decimal text. Grid, population, horizon, energy, cash, events and sampling follow the [simulation specification](SIMULATION_SPEC.md). v1 configuration and event ruleset versions default to 1.
- `RunSummary` includes the experiment and configuration IDs, seed, mode, checkpoint when applicable, status, nullable `lastCommittedTick`, target ticks, terminal reason and provenance. Baselines use `baseline_evaluation`. Q-learning uses `frozen_evaluation` or `online_adaptation` with an existing compatible checkpoint, and adaptation also requires `epsilon`. Queueing performs no simulation work. Editing preserves old IDs and exports. The active head accepts new runs. Removal conflicts with an active or queued run, and deletion also conflicts with any run history. A run policy that differs from the saved default gets an immutable run-only revision and the corresponding configuration hash.
- The browser obtains opaque IDs through the checkpoint catalog. The local operator registers validated files using [the storage CLI](DATA_MODEL.md#sqlite-repository-v1). The server checks population, compatible versions, integrity and seed separation on admission. The catalog exposes compatibility metadata and omits managed paths and full checkpoint provenance.
- List responses carry `schemaVersion`, ordered `items` and `nextCursor`. Pagination defaults to 50 and accepts 1–200. Cursors are scoped to the route and, for run output, the run ID. They are valid for the life of the server process. The snapshot page may return fewer items to stay within 2 MiB of serialized response. Initial snapshots have `tick: null`. Metrics are zero-based and preserve undefined fields and denominators.
- A sampled snapshot can include `agentActions`, a list of `{agentId, action, reward}` records for agents that acted on its `tick`. The action is the executed v1 action ID after conflict resolution. The reward is the sum of that tick's measured reward components. Initial and older snapshots may have `agentActions: null`. An agent absent from the list has no recorded action for that sampled tick.
- Errors use `{ "schemaVersion": 1, "error": { "code", "message", "fields" } }`. Error statuses include 400 for unreadable body encodings, 403 for a rejected Host, Origin or preflight, 404 for an unknown resource, 409 for incompatible state or checkpoints, 413 for a body over 128 KiB, 422 for invalid fields or cursors, 429 for a full queue, and 500 or 503 for a sanitized service or storage failure. Cross-field errors include a message describing the invalid relationship. Allowed browser origins can read the same error envelope as a local client.

## Local HTTP boundary

Bind to loopback. Accept `127.0.0.1`, `localhost` and `[::1]` as Hosts, optionally with a valid port. Browser Origins must match the exact request origin or the configured allowlist. Default development origins are `http://127.0.0.1:5173` and `http://localhost:5173`. Set `SWARMLAB_ALLOWED_ORIGINS` to a comma-separated list of explicit loopback HTTP origins to replace those defaults. CORS allows GET, POST, PUT, DELETE and the `Content-Type` request header. Direct local requests without an Origin can use the API. Forwarded Host values never extend the allowlist.

## Results and exports

The v1 export includes run and experiment identity, normalized configuration, run provenance, coverage and ordered tick metrics. A request captures the current committed prefix. Later commits cannot extend that response. Queued, running, failed and cancelled runs can be exported, including runs without any committed ticks. A completed run can have short coverage after extinction. The export contains only observed ticks.

Pass the `revision` issued by Results or a JSON export to download either format for the same coverage, even if the worker has advanced. Revisions are scoped to a run and server process. An unavailable revision returns `409 results_changed`. Refresh Results after restarting the server. Exports are UTF-8 attachments named `swarmlab-{id}.csv` or `swarmlab-{id}.json`. Either format returns `413 export_too_large` above 48 MiB of encoded data, with no truncated attachment. Two concurrent downloads are allowed. Additional requests receive `429 export_busy`. Chart data remains available through paginated metrics. See [Export v1](DATA_MODEL.md#run-export-v1) for the CSV layout and coverage fields.

### Seasonal runs

Experiment schema v1 accepts world ruleset v1 or v2. For world ruleset v2, `seasonalRegrowth` must be a boolean. Use `false` for constant regrowth and `true` for the alternating regional schedule. World ruleset v1 uses the existing request and response fields. World ruleset v2 accepts Random and Rule-based baseline runs. Both checkpoint file schemas use world ruleset v1. Catalog metadata reports the file schema in `versions.schema`.

A v2 committed tick includes a `regrowth` object in metrics and JSON export. It records `decisions`, `localFood` (decisions with food in the current or a cardinal neighboring cell), `moves` (executed one-cell moves), `lowEnergy` (decisions at energy 50 or below), `missedMeals` (low-energy decisions without an Eat action), and `westStock` and `eastStock` (total patch stocks before actions). The CSV export for v2 adds the same fields as columns. Compare treats different world versions or regrowth modes as different scenarios.

### Travel costs

World ruleset v3 requires both `seasonalRegrowth` and `movementEnergyCost`. The latter is a whole number from 0 to 10. Both fields are part of the normalized configuration and run identity. V3 uses the v2 decision-time measurements and accepts baseline policies. The v1 and v2 records omit `movementEnergyCost` and charge one energy unit for a move. Compare treats different costs as different scenarios.

## Comparisons

Send one to twelve unique run IDs per group. Each ID belongs to one group. The optional zero-based `tick` defaults to the final tick of the shortest planned horizon and must lie within every run's planned horizon. The response uses exact committed coordinates through each captured run status. Its shared `plotTicks` include tick zero, a bounded grid through the longest horizon, the analysis tick and each captured endpoint. Run `values` align one-for-one with these ticks. `null` identifies a missing or undefined plotted value. Each run also returns its exact analysis-tick outcome and its source or missing reason.

The server returns `409 incompatible_comparison` for unsupported scenario, ruleset or selected measurement versions. Compatible responses include descriptive group summaries and seed-level pairing diagnostics. The pairing summary reports candidate minus reference, with a count, median and observed range when estimable. Wide derived values use exact decimal or fraction text. See [comparison protocol](EXPERIMENT_PROTOCOL.md#interactive-comparison) for match and coverage rules. Two comparison requests may be in progress. Additional requests receive `429 comparison_busy`. A comparison reading over 48 MiB of measurements or producing over 8 MiB returns `413 comparison_too_large`.

## Lifecycle and WebSocket

The server starts one run at a time. A full 32-job queue returns `429 queue_full`. If the horizon and sampling interval can produce more than 256 snapshots, run creation returns `422 snapshot_budget_exceeded`. Choose a longer `snapshotEvery` in a new experiment. The execution deadline is ten minutes per worker.

The read-only Settings route reports the caps applied by the running service. If a storage commit ever reaches the snapshot count cap after admission, the worker stops with terminal reason `snapshot_budget_exceeded` and retains the committed prefix.

Valid paths are queued → running → completed, failed or cancelled. Queued jobs may also become cancelled or failed before execution. Cancellation and a completed final tick contend for the same storage transaction. The first outcome to commit determines the immutable terminal state. An active cancellation keeps the last committed tick and stops the worker at a tick boundary or after a short grace period. Restart marks abandoned queued and running work failed with `server_restarted` and keeps committed output. See [Data model](DATA_MODEL.md).

Connect to `/ws/runs/{id}` from an allowed origin. This is a receive-only stream. Text frames carry `schemaVersion: 1`, `runId`, `sequence` starting at 1, and `type`. An update has `run` using the REST run summary and `snapshot` using the REST snapshot shape or `null`. The first frame has type `status` or `terminal` and includes the latest committed snapshot when available. Subsequent `progress` or `terminal` frames carry a snapshot only when a newer one is available. Read `run.lastCommittedTick` for the measurement cursor. REST remains available for the full history.

Eight connections can subscribe at once. The stream coalesces intermediate states, samples at most four times per second per connection, and caps serialized frames at 1 MiB. A `terminal` frame is followed by a normal close (`1000`). A post-upgrade internal or artifact error sends type `error` with the REST `error` shape and closes with `1011`. Slow sends close with `1013`. Client messages close the receive-only stream with `1008`. A denied upgrade, including when all eight slots are occupied, returns HTTP 403.
