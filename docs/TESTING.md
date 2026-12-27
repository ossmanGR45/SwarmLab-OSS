# Testing and verification

SL-001 verifies documentation, links, backlog dependencies and Git state. SL-002 adds executable CI for the backend and frontend scaffolds. The table describes additional test coverage as the associated components land.

| Layer | Tests and fixtures | Gate |
| --- | --- | --- |
| World | Pytest pins RNG v1 patch placement and checks seed variation, isolated state, configuration and grid bounds, and regeneration against capacity and non-patch cells across grid sizes. | SL-003. |
| Agents and scheduler | Pytest pins action IDs, spawn positions and seeded resolution, then checks immutable snapshots, legal masks, invalid-action rollback, metabolism, death, stop conditions and economy contention through a test adapter. | SL-004. |
| Economy | Pytest checks known transfers, legal ranges and capacity limits, market contention, job resets, death settlement, atomic rollback, and ledger replay against physical balances across seeded runs. | SL-005. |
| Events | Pytest tests event timing and overlap and checks that modified tick rules preserve applicable invariants. | SL-010. |
| Headless baselines | Pytest pins heuristic priorities and spatial ties, checks legal random choices and independent streams, and runs both policies through the CLI twice. Fixtures verify shared initial state, final state and measurements, ledger digests, and invalid CLI inputs. | SL-006, with later regression in SL-022. |
| Policy interface | Pytest swaps both baselines and a test policy through the same episode interface and checks immutable observations, masks, reset and state hooks, conflict outcomes, next-decision timing, terminal transitions and rollback on a failed hook. Existing CLI fixtures pin baseline behavior. | SL-007. |
| Tabular Q-learning | Pytest checks all encoding rows and boundaries, hand-calculated masked and terminal updates, reward components against ledger fixtures, independent tables, seeded exploration, greedy ties, and frozen-state stability. | SL-008. |
| Training and checkpoints | Epsilon schedule, checkpoint round trip, version and shape validation, and frozen evaluation byte stability. | SL-009. |
| Metrics | Known fixtures for all-zero Gini, extinction, undefined denominators, event timing, partial runs and recovery threshold. | SL-011 and SL-012. |
| Storage and API | Migrations, visibility only after commit, cursor limits, validation errors, incomplete data and restart reconciliation. | SL-013 and SL-014. |
| Worker and streaming | Saturated queues, cancellation races, crash recovery, reconnect, disallowed origins and slow consumers. | SL-015 and SL-021. |
| Browser and export | Vitest for forms, empty/error states and chart alignment. Playwright for create, run, reconnect, inspect, cancel, compare and export using real local run data. | SL-016 through SL-019, full slice at SL-022. |
| Performance and security | Bounded benchmark smoke, resource caps, defensive input validation, safe artifact access, checkpoint size rejection and CSV integrity. | SL-021 through SL-023. |

## CI and local checks

The GitHub Actions workflow defines separate backend and frontend jobs on `ubuntu-latest` and `windows-latest` for pull requests and pushes to `main` or `codex/` working branches. Run the same checks locally with the [development toolchain](DEVELOPMENT.md#toolchain).

From `backend/`, run the following checks.

```text
uv sync --locked
uv run --no-sync ruff check .
uv run --no-sync ruff format --check .
uv run --no-sync mypy src
uv run --no-sync pytest
uv build --no-build-isolation
```

From `frontend/`, run the following checks.

```text
npm ci
npm run lint
npm run typecheck
npm run test:ci
npm run build
```

The backend smoke test verifies the installed ASGI application's OpenAPI metadata. Run `uv run --no-sync pytest tests/test_runner.py tests/test_rest.py tests/test_app.py` for the worker and API checks. The suite uses temporary stores and actual Uvicorn upgrades on an ephemeral loopback port. The partial IPC frame regression runs on POSIX. The frontend suite checks builder and laboratory interactions with controlled API and stream responses. Run `npm run test:ci -- src/Laboratory.test.tsx src/worldGeometry.test.ts` for reconnect, terminal and cancellation states, inspector fields, and grid drawing and hit testing. SL-022 runs the browser workflow and bounded capacity smoke in CI on Windows and Linux. Heavy paired studies run separately from routine PR checks. See [status](../planning/STATUS.md) for recorded verification.

## Decision Replay verification

From the root run `uv run --project backend --no-sync python research/decision_replay.py`. The generator checks the SL-020 archive digest and frozen checkpoint table, reconstructs a single case, and compares initial and final states, ordered action digest, all survival counts and frozen table bytes. It checks the Agent 6 highlights and compares the generated JSON with the tracked example after newline normalization. The example is limited to 1 MiB. This is a compatibility check on the current tree. The original prespecified study still uses its archived revision.

From `frontend/`, run `npm run build` and `npm run test:e2e -- decisionReplay.e2e.ts`. The npm pretest builds the standalone HTML. The tests cover keyboard seeking, ranked values, selection, playback, terminal behavior, offline rendering and viewport widths of 320, 810 and 1440 pixels.

For local recording, run `uv run --no-sync pytest tests/test_decision_traces.py tests/test_rest.py tests/test_storage.py` from backend. Compare traced and plain samples, including actual actions and rewards, across the three supported policies. Check inactive and partial runs, backup and restore, budget enforcement, corruption and export compatibility. From frontend, build and run `npm run test:e2e -- trace.e2e.ts` to inspect selected actions, navigate by keyboard across sparse map samples and delete a recording. From the root, profile the [worker overhead](PERFORMANCE.md#decision-recording-overhead) separately from correctness checks.

## Full browser workflow

The browser tests use [Playwright](https://playwright.dev/docs/ci), pinned as an Apache-2.0 development dependency. The test launcher serves the built frontend and the normal API over one ephemeral loopback origin. Each test uses its own temporary SQLite and artifact store.

From the repository root, install the locked backend environment with `uv sync --project backend --locked`. From `frontend/`, run:

```text
npm ci
npx --no-install playwright install chromium
npm run build
npm run test:e2e
```

On Linux, use `npx --no-install playwright install --with-deps chromium` to install the browser libraries alongside Chromium. To use an installed Chromium-compatible browser, set `CHROME_PATH` to its executable. Failed local tests keep a Playwright trace under `frontend/test-results/`.

The suite creates and starts seeded experiments through the UI. One test inspects a running simulation, reconnects after an injected disconnect on the real WebSocket, and verifies that cancellation and partial coverage persist after reopening the run. The other runs the Village example twice and compares the committed metrics and snapshots, checks the JSON and CSV downloads, and verifies a zero difference for the matched seed.

The experiment library workflow also tests SQLite v1 migration, revision isolation, archived history, paired baseline runs from Laboratory, Unicode search, keyboard confirmation, and high-contrast preference persistence.

## Local packaging smoke

Build the frontend with the locked installation from [Deployment](DEPLOYMENT.md#install-and-start). Sync the locked backend with development dependencies and run `uv run --project backend --no-sync python scripts/package_smoke.py` from the root. The Windows and Ubuntu frontend CI jobs run this after the production build. The smoke verifies an isolated wheel install, reproducible metrics and snapshots, and the backup and restore commands.

The packaging check compares the installed version with the backend manifest, browser manifest and lock, OpenAPI snapshot and served API. It builds and installs the [local ZIP](DEPLOYMENT.md#install-the-local-zip) with required hashes and checks the browser notices. Use `--out artifacts/candidate` to retain the checked files in a new directory. Repeat from a clean checkout for release review.

## Capacity smoke and frozen study

From the repository root, run:

```text
uv run --project backend --no-sync python -m benchmarks.local_capacity --smoke --out artifacts/local-capacity-smoke.json
```

The smoke checks 100 committed ticks and 11 snapshots with 50 agents on the headless and served paths. The watchdog allows 90 seconds per isolated process. The target is coverage and stall detection on shared runners. Use the [capacity report](PERFORMANCE.md#sl-021-capacity-measurements) for workstation performance.

Use the clean distribution’s `study-v1` branch (historical source `9ec4967`) for the frozen SL-020 `check-plan`, `verify`, and `replay` commands. The freeze record matches the entire backend source tree at that revision. The v1.0 release has a different backend tree after the SL-021 API and storage changes. [Held-out reproduction commands](../research/EVALUATION_V1.md#provenance-and-reproduction)

Record the checked revision or working tree, platform, exact commands, exit codes, results, and artifacts where applicable. Record skipped or blocked checks separately. Deterministic fixtures assert observable behavior and document synthetic inputs. Never use fabricated outputs for acceptance. Independent review and verified evidence are required by [Contributing](../CONTRIBUTING.md).

## Synchronized comparison

Run `uv run --no-sync pytest tests/test_decision_traces.py tests/test_rest.py` from backend for full and partial populations, matched and different starts, extinction, cancelled prefixes, frozen checkpoints and atomic pair rollback. From frontend run `npm run test:ci`, `npm run build` and `npm run test:e2e -- decisionComparison.e2e.ts`. Exercise keyboard navigation, held maps, playback, a narrow viewport and the switch back to Outcomes. See [comparison measurements](PERFORMANCE.md#decision-comparison-overhead).
