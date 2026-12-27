# Threat model

The MVP assumes one local operator on a trusted machine. Treat browser requests, imported scenarios and checkpoints, stored artifacts and dependency inputs as potentially untrusted. Assets include runs and research integrity, local compute and disk capacity, and other files reachable by the operator account. The mitigations below are implementation requirements or proposed controls. Verification is scheduled in [Testing](TESTING.md).

| Risk | Control | Residual limitation |
| --- | --- | --- |
| Requests from an untrusted website to a local service | Bind to loopback and apply the same Host and exact browser Origin checks to HTTP and WebSocket upgrades. | Local processes and permitted origins retain authority within the MVP trust boundary. |
| CPU, memory or disk exhaustion via runs, exports, events or subscriptions | Bound queued runs, worker count, runtime, snapshots, and WebSocket connections and frames. Coalesce updates and disconnect slow subscribers. | Hardware capacity varies and retained artifacts can accumulate across runs. SL-021 measures the limits. |
| Reading or writing outside the artifact root | Generate server-owned artifact keys, reject user-supplied paths, resolve and verify containment, handle links safely, and publish atomically. | Processes running as the local user can still modify their own files. |
| Unsafe checkpoint or database input | Use bound SQLite parameters, data-only checkpoint formats and validated sizes, shapes and versions. Verify artifact hashes against manifest metadata. | Integrity checks detect corruption relative to a manifest. Trusted provenance requires its own control. |
| Misleading reports, sensitive logs and spreadsheet formulas | Preserve provenance and partial status, redact private data, and serialize CSV text so it is safe for spreadsheet import. | Operators must protect exported artifacts and avoid sharing local paths and private data. |
| Dependency and CI compromise | Use locked dependencies, documented licenses, least-privilege workflow tokens and reviewed updates. Keep secrets out of untrusted build contexts. | Local toolchain and upstream registries remain dependencies. |

Decision recording uses distinct IDs and a bounded range verified at admission. The worker checks the uncompressed tick and run budgets before sending data. The supervisor checks them again before storing payloads. Reads verify checksums and cap decompression output. A checksum detects accidental damage and cannot authenticate a store controlled by an attacker. Trace deletion removes logical records. Prior backups and unused database pages may still contain data.

Admission bounds each run's planned snapshots. The storage transaction also checks the actual count before publishing a snapshot. A rejected commit preserves the last committed metric and snapshot. **Settings** shows per-run and per-file limits. The data volume must accommodate the accumulated database and retained artifacts.

Avoid accepting arbitrary code, plugins or external URL fetches in the MVP. Public hosting requires a separate approved threat model, authentication, authorization, quotas, monitoring and privacy work. Follow [SECURITY.md](../SECURITY.md) for reporting.

## Decision comparison

Head-to-head admission applies the normal scenario, queue, trace and frozen checkpoint checks inside one SQLite write transaction. The index uses two distinct terminal run IDs, one consistent read transaction and the shared comparison semaphore. Only recorded decision differences and coverage leave the index route. Frame endpoints accept bounded tick numbers and resolve stored artifacts internally. A deleted recording cannot be recovered through comparison. Data already displayed in another tab may remain until its next read.
