# Project status

The local lab includes SL-001 through SL-023 and SL-025 through SL-039. See the [roadmap](../ROADMAP.md) and [backlog](BACKLOG.md) for the next experiments. [SwarmLab v1.0.0](https://github.com/ossmanGR45/SwarmLab-OSS/releases/tag/v1.0.0) is the first public release.

## v1.2.0 release verification

The owner approved [Learning Dynamics](../docs/releases/v1.2.0.md), including SL-038, SL-039 and ADR 0011. Independent release review checked compatibility, version consistency and the archive. The handoff now records removal of the raw working files. The release preserves the original study branch.

- Windows x64, Python 3.14.6, uv 0.13.12. From backend, `uv sync --locked --offline`, `ruff check .`, `ruff format --check .`, `mypy src` and `python -m pytest -q -rs --tb=short` passed with 312 tests and one POSIX-only skip. `python -m pytest -q ../research/test_food_audit.py ../research/test_budget.py` passed seven tests.
- Node 24.22.3, npm 11.19.1 and Chrome. In frontend, `npm run lint`, `npm run typecheck`, `npm run test:ci`, `npm run build` and `npm run test:e2e` passed with 35 unit and 12 browser tests.
- From the root, `python research/decision_replay.py` verified 73 ticks and `python -m benchmarks.local_capacity --smoke --out <fresh-file>` verified 100 ticks and 11 snapshots on both paths. The offline packaging attempt lacked a cached dependency. With network access, `uv run --project backend --no-sync python scripts/package_smoke.py --out <fresh-directory>` verified the installed package, matching runs, exports, backup and restore.

## v1.1.0 release verification

The owner approved publication of [Decision Intelligence](../docs/releases/v1.1.0.md) with SL-036 and SL-037 together. Independent release review checked the packaged frontend, Python modules, attribution, security policy, links and captioned video. [GitHub CI](https://github.com/ossmanGR45/SwarmLab-OSS/actions/workflows/ci.yml) checks Ubuntu and Windows.

- Repeated the SL-037 backend and frontend commands below at 1.1.0 on Windows x64. All 303 backend, 35 frontend and 12 browser tests passed. One POSIX-only test skipped. A Windows connection reset was logged during browser test shutdown. The assertions passed.
- Verified the 73-tick replay, both capacity smoke paths and `uv run --project backend --no-sync python scripts/package_smoke.py --out <fresh-directory>`. The ZIP includes the wheel and built frontend. The checksum manifest covers the three packages, comparison film, captions and offline replay.
- Installed the v1.0.0 and v1.1.0 ZIPs in separate environments. Created a 100-tick Village run with a registered checkpoint under v1.0.0. Backed up schema 2, restored a copy, upgraded it to schema 3 and compared run metadata, metrics, 101 snapshots, checkpoint catalog and JSON export content excluding the per-server revision token. The old run had no decision data. A fresh comparison returned 489 paired decisions. Restoring the original backup under v1.0.0 preserved schema 2 and the same historical results.

## SL-037 local verification

The owner approved all eight [comparison decisions](../docs/decisions/0010-decision-comparison.md). SL-019 and SL-036 are implemented.

- Windows x64, Python 3.14.6, Node 24.22.3 and Chrome. In backend, `ruff check .`, `ruff format --check .`, `mypy src` and `python -m pytest -q --tb=short` passed with 303 tests and one POSIX-only skip. Tests cover atomic rollback, full population and sparse trace prefixes, identical frozen policies, seed and build differences, cancellation, extinction, deletion and generated OpenAPI.
- In frontend, `npm run lint`, `npm run typecheck`, `npm run test:ci`, `npm run build` and `npm run test:e2e` passed with 35 unit tests and 12 browser tests. The Chrome suite exercised the launch, playback, keyboard controls, held maps, 320 px layout and Outcomes switch. A Windows connection reset appeared at disposable server shutdown during the sparse trace test. Its assertions passed. After refining the viewer copy and retry control, the frontend checks and all four cases in `npm run test:e2e -- decisionComparison.e2e.ts trace.e2e.ts` passed again without the reset. Checked 193 local documentation links and `git diff --cached --check`.
- From the root, `uv run --project backend --no-sync python scripts/package_smoke.py` verified the installed app, two matching 100-tick runs, 101 snapshots each, restored exports and checkpoint. `python -m benchmarks.decision_comparison` measured [indexing and serialization](../docs/PERFORMANCE.md#decision-comparison-overhead) for two population sizes.
- Independent review identified stride rounding, distinguishing checkpoints, handling deletion during playback and a terminal-state admission race. All four were addressed. A 12-agent, 3,333-tick regression test checks that the launcher stays within the 10,000-decision limit.
- Seed 42 Village produced 489 paired decisions across 57 shared ticks. At tick 0 Agent 0 waited under Rule-based and moved north under Random. The latter run ended in extinction after 57 ticks. Rule-based reached 100. This example establishes no causal effect.

## SL-036 local verification

The owner approved [DecisionTrace v1](../docs/decisions/0009-decision-traces.md) after SL-034. Independent review identified plan integrity, worker cutoff, API typing and migration coverage issues. Follow-up review found no remaining blockers. The checksum now covers the uncompressed size too.

- Windows x64, Python 3.14.6. From backend, `ruff check .`, `ruff format --check .`, `mypy src` and `python -m pytest -q --tb=short` passed with 298 tests and one POSIX-only skip. Tests cover action, reward and state parity, partial runs, migration, damaged recordings, retention, export stability and bounds. The generated OpenAPI description matches the API.
- From frontend, `npm run lint`, `npm run typecheck`, `npm run test:ci`, `npm run build` and `npm run test:e2e` passed with 34 unit tests and 10 Chrome tests, including keyboard seeking, sparse coverage, narrow layout and confirmed deletion.
- From the root, `python research/decision_replay.py` verified 73 ticks. `python -m benchmarks.local_capacity --smoke --out artifacts/trace-capacity.json` verified both paths at 100 ticks and 11 snapshots. `uv run --project backend --no-sync python scripts/package_smoke.py` verified two installed runs and backup restoration.
- `python -m benchmarks.decision_traces` measured [10.4% Village overhead and 21.6% at maximum selection](../docs/PERFORMANCE.md#decision-recording-overhead). Use a larger stride to reduce overhead.

## SL-024 release verification

The [release notes](../docs/releases/v1.0.0.md) map the four delivery gates to tests, measured results and documentation. The Windows x64 candidate checks used Python 3.14.6, uv 0.13.12, Node 24.22.3, npm 11.19.1 and Chrome 159.

- The [backend and frontend checks](../docs/TESTING.md) passed 285 backend tests, 34 frontend tests and eight browser tests. The POSIX-only pipe test skipped on Windows. The capacity smoke covered 100 ticks and 11 snapshots on both paths.
- The [packaging check](../scripts/package_smoke.py) reproduced two 100-tick runs, 101 snapshots per run, matching exports and a verified checkpoint after restore.
- The [reproduction procedure](../research/EVALUATION_V1.md#provenance-and-reproduction) verified all 30 held-out roots and replayed the prespecified eight cases on the separate study-v1 branch. The current lab verified the 73-tick [Decision Replay](../docs/demo/README.md).
- The project uses [Apache-2.0](../LICENSE). The owner approved the release with a [sole moderator](../CODE_OF_CONDUCT.md). [CI runs](https://github.com/ossmanGR45/SwarmLab-OSS/actions/workflows/ci.yml) cover Ubuntu and Windows.

## Village renderer verification

The Village and Grid views share [world geometry](../frontend/src/worldGeometry.ts). Tests covered stock levels 0 through 10. A browser check reopened a completed run, cycled two agents on one cell in both views and confirmed keyboard access at narrow widths. Independent review verified that the [art generator](../frontend/art/build_village.py) reproduced the sprite sheet with 512 distinct character tiles.

## SL-038 food audit

Local implementation on `codex/sl-038-food-audit` from `47640ab`. SL-020 and SL-034 complete. [Protocol](../research/FOOD_PROTOCOL_V1.md) at `e9ed514`, clean measurement revision `ed60d3b`. See the [report](../research/FOOD_RESULTS_V1.md) and [per-world data](../research/food-v1.csv). No changes to scientific rules, simulator, app, checkpoints or replay.

Windows 11 x64, Ryzen 5 7535HS, 16,452,968,448 bytes RAM, Python 3.14.6. Commands below exited 0. From the repository root in PowerShell with backend/.venv/Scripts executables (shown by name) we ran the following.

- `python research/food_audit.py artifacts/food-v1` took 3.86 s wall and 3.58 s process CPU internally. All 20 training and 40 development episodes matched plain copies on ordered outcomes, living series, final state, stop and applicable table bytes. Matched initial hashes across policies. Every Harvest and Eat execution matched its ledger entry. No failures. Frozen Eat rate undefined on all ten roots.
- `python research/food_summary.py artifacts/food-v1 research/food-v1.csv` exported 60 rows. `python -m pytest -q research/test_food_audit.py` passed three tests including contention, corrupted ledger, zero denominators and updated zero. `ruff check research/*food*.py`, `ruff format --check research/*food*.py` and `git diff --cached --check` passed. `python research/decision_replay.py` verified all 73 historical ticks separately.
- From backend, `ruff check .`, `ruff format --check .`, `mypy src` and `python -m pytest -q --tb=short` passed with 303 tests and one platform skip. Research-only change, no frontend or hosted CI run.
- Independent review checked all 60 raw files and reconstructed the archived table digest from training coverage. The report clarifies the embedded historical plan versus active roots, shock settings and bootstrap seed. Follow-up review confirmed the summary and report against raw evidence. One checkpoint limits interpretation. SL-039 requires an approved protocol.

## SL-039 protocol draft

[Draft only](../research/TRAINING_BUDGET_PROTOCOL_V1.md). SL-038 is complete locally. Owner approval remains pending. The v1 checkpoint contract limits a schedule to 50 episodes. No simulations, training or held-out measurements ran for this draft.

On Windows with backend Python 3.14.6, an inline standard-library check using `backend/.venv/Scripts/python.exe -` expanded the draft labels in memory. All 1,031 derived roots were unique and disjoint from 100 distinct reserved roots across the SL-020 plan, seasonal study, SL-038 development and seed 42. Checked five document targets including anchors. Recomputed episode-20 exploration, 4,680 planned episodes and the 43.3 MB storage estimate. Independent review found no blockers. The draft now fixes the plateau coverage denominator and requires both sides of Buy transfers. `git diff --cached --check` passed. No executable changes or hosted CI.

## SL-039 extended schedules

Owner accepted [ADR 0011](../docs/decisions/0011-extended-training.md) on 2026-12-28. Implementation `f924907` from `c903d44`. [Protocol revision 2](../research/TRAINING_BUDGET_PROTOCOL_V1.md) supersedes the three-budget proposal and awaits approval. No SL-039 training or evaluation cases ran.

- Windows x64, Python 3.14.6. From backend with .venv/Scripts executables, `ruff check .`, `ruff format --check .`, `mypy src` and `python -m pytest -q -rs --tb=short` passed. 312 passed in 39.19 seconds, one POSIX pipe test skipped. Tests dispatch all five budgets and the 51-episode boundary with episode execution mocked. They exercise real serialization, frozen evaluation on a synthetic table, catalog import and admission, schema mismatches, invalid schedules, excess work and seed overlap. No long learning run was used for verification.
- From root with backend/.venv/Scripts executables, `python research/decision_replay.py` verified 73 ticks and `python -m pytest -q research/test_food_audit.py` passed three tests. Inline `backend/.venv/Scripts/python.exe -` used the draft label rules and TrainingPlan constructors to verify all 100 plans, exploration values and 20,031 distinct roots disjoint from 100 reserved roots. Saving the archived checkpoint to a temporary file reproduced all 128,634 bytes. Checked five protocol links, 37,620 planned episodes, estimated storage and `git diff --cached --check`.
- Independent review found no blockers. Retained the legacy v1 Python constant after review and repeated backend checks. Catalog metadata derives from the validated plan. No frontend or hosted CI run. Extended files require updated readers. Runtime and storage projections await measurements.

## SL-039 study verification

The owner approved revision 2 at `5690bb7`. Branch `codex/sl-039-budget-study` froze the [runner](../research/budget_run.py), [analysis](../research/budget_analysis.py), [protocol](../research/TRAINING_BUDGET_PROTOCOL_V1.md) and [expanded manifest](../research/budget-v1.json) at `44fcdb5` before execution. [Results and limitations](../research/TRAINING_BUDGET_RESULTS_V1.md) · [Offline charts](../research/budget-results-v1/index.html).

Windows 11 x64, Ryzen 5 7535HS, 16,452,968,448 bytes RAM, Python 3.14.6, SwarmLab 1.1.0. From the clean OSS checkout root using backend/.venv/Scripts executables, the following commands exited 0.

- `python research/budget_run.py --manifest research/budget-v1.json` checked 20,031 derived roots. `python -m pytest -q research/test_budget.py research/test_food_audit.py --tb=short` passed seven tests. Initial fixtures caught a percentile rank error and a mock revision error. Both were corrected before the freeze. Development tests checked plain training action and table parity, contention, both legs of Buy, unavailable rates, crossed bootstrap axes and isolated end-to-end output. Independent preflight review prompted completion, hash and remaining resource checks in analysis.
- `python -u research/budget_run.py artifacts/sl039-v1` produced 100 frozen models, 33,400 training episodes, 100 pre-save checks and 4,120 development and evaluation cases. No failures, timeouts or missing survival pairs. Training plus reload preparation took 1,272.99 seconds. Development added 32.64 seconds before held-out evaluation. `python -u research/budget_analysis.py artifacts/sl039-v1 artifacts/sl039-v1/analysis` completed all 10,000 crossed draws per eligible contrast. Collection and analysis together took 23 minutes 54 seconds, below 60 minutes. Output totaled 246,438,147 bytes, below 1 GiB.
- `python research/budget_verify.py artifacts/sl039-v1` checked 37,620 episodes and 24,054,172 decisions, including coverage, food counts, checkpoint digests, all eight prespecified first-world replays and an independent bootstrap from survivor counts. Independent results review reproduced the 62.65-point gain and 58.75–66.40 interval, costs and exploratory survivor counts. No blockers. The meal-history breakdown was added after the primary analysis.
- `python research/budget_report.py artifacts/sl039-v1 artifacts/sl039-review` generated the final review copied into research/budget-results-v1. `ruff check research/*budget*.py`, `ruff format --check research/*budget*.py`, `python -m pytest -q research/test_budget.py research/test_food_audit.py` and `git diff --cached --check` passed. Node 24.22.3 ran `node check.mjs research/budget-results-v1/index.html` using the data-picture checker and `node artifacts/sl039-qa.cjs research/budget-results-v1/index.html` using local headless Chrome. Nine figures, keyboard disclosures and 390 and 1440 px layouts passed. Research-only change, no application or hosted CI run.
- [SL-039-review.zip](https://github.com/ossmanGR45/SwarmLab-OSS/releases/download/v1.2.0/SL-039-review.zip) (3,993,836 bytes) contains the report, analysis including excluded cells, coverage, manifests and all 100 checkpoints. A Python zipfile CRC and source byte comparison passed. All archived checkpoint tables decoded and matched the manifest. The archive omits raw logs. After verification the owner requested removal of the working directory. Raw logs require a rerun.
