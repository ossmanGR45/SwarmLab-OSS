# Performance budgets and measurement

These are planning targets from the [master plan](MASTER_PLAN.md). The SL-021 results below cover one documented workstation. The [SL-012 development pilot](../research/PILOT_V1.md) records single-process measurements.

| Item | Target or reference |
| --- | --- |
| Standard scenario | Default 50 agents, reference benchmark at 100 agents, 1,000 ticks. |
| Stress scenario | Up to 500 agents as an experimental limit, subject to profiling and validated configuration caps. |
| Headless wall time | Under 30 seconds for the 100-agent, 1,000-tick reference on documented hardware. |
| Peak headless memory | Under 512 MB for that reference, on documented hardware. |
| Runtime requirements | CPU-first with no mandatory paid calls, cloud system or GPU. |

The SL-012 heuristic profile completed 1,000 ticks for populations 50, 100 and 500. The two reference runs at 100 agents took 2.940–2.977 seconds with 26.3 MiB peak working set on the Windows pilot host. The single 500-agent run took 10.385 seconds with 28.1 MiB peak working set. [Raw measurements](../research/pilot-v1.json)

## Local service limits

Settings reads these limits directly from the running service. The accepted worker and stream architecture remains the basis for the caps. [Worker decision](decisions/0005-local-application-architecture.md#sl-015-worker-and-stream-design)

| Resource | Enforced limit |
| --- | --- |
| Worker | One active simulation process per data directory, 600 seconds from worker launch. |
| Queue | 32 pending runs. A full queue returns `429 queue_full`. |
| Snapshot payload | 256 snapshots per run including the initial state, up to 512 KiB each and 128 MiB of payload per run. Admission rejects schedules over the count cap. The store checks the actual count before publishing. |
| Snapshot reads and checkpoints | Up to 2 MiB per snapshot response and 8 MiB per checkpoint file. |
| Live stream | Eight connections per server, up to four updates per second per connection, 1 MiB per serialized frame, and a one-second send deadline. |
| Results | Two in-flight exports up to 48 MiB each and two in-flight comparisons. A comparison reads at most 48 MiB of metrics and returns at most 8 MiB. |

These are fixed service caps. The builder's duration and snapshot interval control work and storage for each run. The local data directory and permitted origins are set at server startup. Snapshot budgets are per run. Plan retention for accumulated databases and artifacts. The worker limits scenario size, concurrency, output and execution time. RSS measurements inform capacity planning.

## SL-021 capacity measurements

The [local capacity harness](../benchmarks/local_capacity.py) runs an isolated process for each of three headless and three served repetitions per scenario. Both paths use the rule-based policy, seed 201, no events and a 1,000-tick horizon. The reference uses 100 agents on a 20 × 20 grid with a stride of 100. The stress case uses 500 agents on a 100 × 100 grid with a stride of 4.

From the repo root with the locked backend environment, run:

```powershell
uv run --project backend --no-sync python -m benchmarks.local_capacity --out artifacts/local-capacity-v1.json
```

The headless clock covers world creation through the last tick with reward, metric and snapshot collection enabled. The served clock covers run submission through receipt of the terminal WebSocket frame. It includes queue polling, spawning, action packing, IPC, durable writes and stream delivery. Startup, first snapshot, snapshot paging and JSON export timings are also logged separately. Working set peaks cover the headless process or the process shared by Uvicorn and the benchmark client. Browser playback measurements follow below.

All 12 cases completed all 1,000 ticks. The measurement used revision 8841519 on Windows 11 build 26300 (AMD64), CPython 3.14.6, AMD Ryzen 5 7535HS with Radeon Graphics, 12 logical processors, 15.32 GiB usable RAM and the Turbo power plan. The table reports medians and observed ranges across three repetitions. Peak working set is the maximum across each set of repetitions. [Raw measurements and dependency versions](../benchmarks/local-capacity-v1.json)

| Scenario | Path | Wall seconds | Ticks/second | Max peak working set (MiB) | Snapshots |
| --- | --- | ---: | ---: | ---: | ---: |
| Reference | Headless | 4.72 (3.02–4.74) | 211.95 (210.76–331.23) | 62.0 | 11 |
| Reference | Local | 13.70 (9.35–15.08) | 72.97 (66.29–106.96) | 77.5 | 11 |
| Stress | Headless | 24.82 (22.66–26.29) | 40.29 (38.04–44.14) | 65.6 | 251 |
| Stress | Local | 41.14 (39.45–42.06) | 24.31 (23.77–25.35) | 90.9 | 251 |

The headless reference met the 30-second and 512 MB targets in every repetition. The dense stress runs stored up to 37.74 MiB of snapshot payload with a largest file of 158,733 bytes. The largest outbound stream frame was 157,519 bytes. The largest snapshot page was 1,984,809 bytes and the largest JSON export was 0.83 MiB. Live service startup took 0.11 (0.09–0.13) seconds. The first live snapshot arrived 1.37 (1.09–1.40) seconds after submission. The reference and dense stress runs stayed within the existing service caps on this host. These measurements cover one active run and one listening client. Boundary tests exercise concurrency, cancellation and limits separately.

## Village playback measurements

The Village example uses the rule-based policy with seed 42, a 12 × 12 grid, 10 agents and a 100-tick horizon. It records the initial state and every committed tick for 101 samples. The stress scenario uses seed 42, a 100 × 100 grid, 500 agents and a 255-tick horizon at the same sampling rate for up to 256 samples. The client caches one page of up to eight recorded frames and also tracks the live frame and recent displayed frames.

The production build ran in headless Chrome 158.0.8127.108 at 1440 × 1000, device scale 1, on Windows x64 build 26300 with an AMD Ryzen 5 7535HS and 15.32 GiB of usable RAM. Node.js 24.22.3 drove one 4× playback pass per scenario and view. Canvas measurements time synchronous animation callbacks that clear and paint the map. They exclude asynchronous GPU rasterization and compositing. The Chrome DevTools Protocol samples the JavaScript heap roughly every 250 ms. Deltas use each page's pre-play heap after garbage collection as the baseline. Retained values come from a second collection at the paused end. This sampling can miss short-lived peaks and excludes native canvas memory.

The benchmark uses a disposable API data directory and creates two runs per scenario. Set `SWARMLAB_DATA_DIR` to a fresh directory and `SWARMLAB_ALLOWED_ORIGINS` to `http://127.0.0.1:4173`, then start the backend on port 8000 using the [local setup](DEVELOPMENT.md). Build the frontend with `npm run build`, then run `npm exec -- vite preview --host 127.0.0.1 --port 4173 --strictPort` from `frontend/`. Set `CHROME_PATH` to the installed Chrome or Chromium executable and run `node benchmarks/village-renderer.mjs http://127.0.0.1:4173` from the repository root. Pass `village` or `stress` as the final argument to measure one scenario. Raw callback and heap samples are written under `artifacts/renderer-benchmark/`.

| Scenario | View | Snapshots painted | Paint p50 / p95 (ms) | Sampled peak heap increase (MiB) | Retained at end (MiB) | Retained after return to live (MiB) |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| Village example | Village | 101 | 0.20 / 0.30 | 1.58 | 0.49 | 0.48 |
| Village example | Grid | 101 | 0.20 / 0.40 | 1.36 | 0.43 | 0.43 |
| 500-agent stress | Village | 256 | 3.00 / 6.60 | 10.13 | 1.43 | 0.76 |
| 500-agent stress | Grid | 256 | 0.80 / 1.30 | 14.15 | 1.39 | 0.71 |

The example read 13 pages and the stress recording read 32, with one extra request per playback to check for newer samples. The largest response was 1,247,561 bytes and held eight samples. Both views painted every recorded frame, including all 256 stress snapshots. Changing views preserved the ordered snapshot digest. An independent seeded rerun reproduced the digest for each scenario.

## Decision recording overhead

Run `uv run --project backend --no-sync python -m benchmarks.decision_traces`. Four alternating pairs per case use a fresh temporary SQLite store, seed 42, Rule-based and a 12 × 12 world. Time covers spawn, execution, IPC, durable commits and worker shutdown, excluding admission, the browser and queue polling. These Windows 11 build 26300 measurements used CPython 3.14.6 and 12 logical processors. They describe this machine only.

| Agents × ticks | Map interval | Decisions | Uncompressed bytes | Off median | On median | Change |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 10 × 100 | 1 | 1,000 | 823,180 | 1.544 s | 1.705 s | +10.4% |
| 50 × 200 | 10 | 10,000 | 8,191,064 | 2.137 s | 2.598 s | +21.6% |

The Village run met the 15% target. The maximum selection exceeded it. Select fewer agents or increase recording stride for long runs. In the compressed build the Village runs ranged from 1.513–1.582 s off and 1.640–1.779 s on. At maximum selection the corresponding ranges were 2.081–2.229 s and 2.352–2.671 s. Earlier uncompressed passes measured +15.1% and +22.7% for Village and +31.2% and +32.9% at the maximum. Host load varied across passes. The 16 MiB cap counts uncompressed decision JSON separately from the existing snapshot budget. Settings also reports stored payload bytes. Neither measure includes SQLite page overhead.

## Decision comparison overhead

Run `uv run --project backend --no-sync python -m benchmarks.decision_comparison`. On Windows x64 with CPython 3.14.6, five passes over each temporary store included trace reads, index construction and JSON serialization. They excluded generating the runs, HTTP and map rendering. Each pair used seed 42 on a 12 × 12 world, Rule-based versus Random.

| Requested agents × ticks | Paired decisions | Index bytes | Median | Range |
| --- | ---: | ---: | ---: | ---: |
| 10 × 100 | 489 | 36,740 | 93.6 ms | 80.6–121.7 ms |
| 50 × 200 | 2,351 | 177,723 | 350.9 ms | 318.7–467.9 ms |

Deaths reduce paired decisions. Worst-case timings remain unmeasured. The endpoint shares two comparison slots and processes one pair of batches at a time. At most 10,000 difference entries and 10,000 shared ticks are possible. Maps and decision details are fetched per tick. The launcher uses the normal worker queue.
