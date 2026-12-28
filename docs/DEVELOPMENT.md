# Development guide

SwarmLab has separate Python and React development entry points. Run the commands below from a terminal at the repository root unless a different working directory is shown.

## Start a task

From the repository root, check your branch and local changes.

```powershell
git status --short --branch
git branch --show-current
git worktree list
```

Read [AGENTS.md](../AGENTS.md), your [backlog entry](../planning/BACKLOG.md), the [handoff](../planning/HANDOFF.md) and the relevant specifications. Preserve independent edits and document prerequisites when missing.

After an initial commit exists and the task's base is approved, an isolated worktree can be created with the host's worktree facility or with Git. For example, from the primary checkout in a writable parent directory:

```powershell
git worktree add -b feat/sl-003-world ../SwarmLab-sl-003 main
git -C ../SwarmLab-sl-003 status --short --branch
```

Use a unique branch and directory for each task. Review other active tasks for overlapping files. At handoff, record the base revision and worktree. Remove a worktree only with authorization and after checking for local changes.

## Toolchain

| Tool | Project baseline | Use |
| --- | --- | --- |
| CPython | 3.14.x, selected by `backend/.python-version` | Backend runtime and tests |
| uv | 0.13.12 | Install the backend into `backend/.venv` from `backend/uv.lock` |
| Node.js | 24.22.3, selected by `frontend/.node-version` | Frontend development, tests and build |
| npm | 11.19.1, bundled with the pinned Node.js release | Install the frontend from `frontend/package-lock.json` |

Make `uv`, `node` and `npm` available on your shell's PATH. An official portable Node.js archive also works when its extracted directory is on PATH for that shell. See the upstream installation instructions for [uv](https://docs.astral.sh/uv/getting-started/installation/) and [Node.js 24.22.3](https://nodejs.org/en/blog/release/v24.22.3).

For a clean operator install and single-origin launcher use [Deployment](DEPLOYMENT.md#install-and-start). Use the separate servers below for development.

FastAPI and Uvicorn provide the ASGI application and server. The pinned `websockets` package supplies Uvicorn's WebSocket protocol on Windows and Linux. Uvicorn and `websockets` use BSD-3-Clause. The other direct runtime dependencies use MIT. React and React DOM render the frontend. Hatchling builds the Python package. Ruff, mypy and pytest run the backend checks. Vite and its React plugin build and serve the frontend. TypeScript and its declarations type-check it, ESLint and typescript-eslint lint it, and Vitest runs its smoke test. TypeScript uses Apache-2.0 and the other direct build and check dependencies use MIT. The [CI workflow](../.github/workflows/ci.yml) targets Windows and Linux.

The frontend test environment uses the pinned MIT-licensed `jsdom` package under the same Node.js version on Windows and Linux. It runs the React builder against controlled HTTP responses in Vitest.

## Start the backend

```powershell
Set-Location backend
uv sync --locked
uv run --no-sync uvicorn swarmlab.api.app:app --host 127.0.0.1 --port 8000 --no-proxy-headers --ws-max-size 1024 --ws-per-message-deflate false
```

The local app exposes its OpenAPI document at `http://127.0.0.1:8000/openapi.json`. In a second PowerShell terminal, check that `(Invoke-RestMethod 'http://127.0.0.1:8000/openapi.json').info.title` returns `SwarmLab`. Stop the server with Ctrl+C. See the [REST contract](API.md) and [operator checkpoint commands](DATA_MODEL.md#sqlite-repository-v1). Set `SWARMLAB_DATA_DIR` in both terminals to use a custom local data directory.

Use one Uvicorn server process for each data directory. The server holds the directory lock until its worker has stopped. Keep ASGI lifespan enabled so the server can reconcile interrupted runs and start the supervisor.

From the repository root, regenerate the checked-in OpenAPI document after changing a route or model.

```powershell
@'
import json
from pathlib import Path
from swarmlab.api.app import app

Path("docs/openapi.json").write_text(json.dumps(app.openapi(), indent=2, sort_keys=True) + "\n", encoding="utf-8", newline="\n")
'@ | uv run --project backend --no-sync python -
```

## View local limits

Open **Settings** in the top navigation to see the effective worker, queue, stream, snapshot, checkpoint and results limits. Release caps are read-only. Set an experiment's duration and sampling interval in the builder. The API accepts 100–10,000 ticks and a sampling interval of 1–10,000 ticks, subject to the combined 256-snapshot admission cap. Environment variables control the local data directory and browser origin allowlist.

## Run a headless baseline

From the repository root, run the two baseline policies with matching seed and scenario settings. The `swarmlab` command is installed by the backend sync and runs independently of the web app.

```powershell
Set-Location backend
uv sync --locked
New-Item -ItemType Directory -Force ../artifacts/sl-006 | Out-Null
uv run --no-sync swarmlab --policy random --seed 42 --width 10 --height 11 --population 10 --ticks 100 > ../artifacts/sl-006/random.json
uv run --no-sync swarmlab --policy heuristic --seed 42 --width 10 --height 11 --population 10 --ticks 100 > ../artifacts/sl-006/heuristic.json
```

Run `uv run --no-sync swarmlab --help` to see inputs and defaults. `--ticks` sets the maximum duration. Extinction can end the run earlier. Seeds are unsigned 64-bit decimal text and are reported as JSON strings.

## Run the seasonal regrowth study

With the backend dependencies installed, run from the repository root:

```powershell
uv run --project backend --no-sync python -m swarmlab.seasonal_study --out artifacts/sl-028-seasonal/v2
```

Use a new output path for each run. Read `mechanism.json` for matched summaries and denominators, `ticks.jsonl` for raw observations, and `manifest.json` for seeds and provenance. Review `survival.json` after examining execution, local food exposure, travel, and missed meals. The [SL-028 protocol](../research/SEASONAL_PROTOCOL_V2.md) defines these quantities.

## Train and evaluate Q-learning

For a longer schedule, supply up to 1,000 distinct roots in `SeedManifest.training`. Keep evaluation roots separate. Check admission without training by constructing a `TrainingPlan` and reading `plan.checkpoint_schema`. A 10-agent, 100-tick scenario permits 1,000 episodes. The default 50 agents and 1,000 ticks permit 100 episodes under the five-million agent-tick cap. Use a [v2-capable reader](DATA_MODEL.md#checkpoint-v2) for schedules longer than 50 episodes.

From the repository root, open Python with `uv run --project backend --no-sync python` and run this small fixture. It saves a local checkpoint and pairs frozen Q-learning and the heuristic on the same held-out root.

```python
from pathlib import Path

from swarmlab.simulation.agents import AgentConfig
from swarmlab.simulation.baselines import BaselinePolicy
from swarmlab.simulation.checkpoints import (
    SeedManifest, TrainingPlan, load_checkpoint, save_checkpoint,
)
from swarmlab.simulation.training import evaluate, train

plan = TrainingPlan(
    width=10,
    height=11,
    agents=AgentConfig(population=10, duration=100),
    seeds=SeedManifest(training=(4, 5, 6), held_out=(7,)),
)
result = train(plan)
path = Path("artifacts/sl-009/training.json")
path.parent.mkdir(parents=True, exist_ok=True)
save_checkpoint(path, result.checkpoint)

checkpoint = load_checkpoint(path)
frozen = evaluate(checkpoint, 7)
heuristic = evaluate(checkpoint, 7, baseline=BaselinePolicy.HEURISTIC)
assert frozen.initial_state_sha256 == heuristic.initial_state_sha256
assert frozen.input_table_sha256 == frozen.final_table_sha256
print(frozen)
print(heuristic)
```

Use the same world settings and held-out roots across policies. Pass `BuildProvenance.capture(source_revision=..., dependency_lock_sha256=...)` to `train()` when recording an experiment from a known revision and lockfile. Use `adapt(checkpoint, seed, epsilon=...)` for a separate adaptation condition with a root outside the training, tuning and declared held-out groups. The example is a mechanics fixture. See [Experiment protocol](EXPERIMENT_PROTOCOL.md) for comparative studies.

Each command writes a schema v1 JSON report with normalized settings, algorithm versions, an initial-state hash, final patch and agent state, market balances, stop reason, counts of executed actions and conflicts, and basic run measurements. The two examples share the same `initial_state_sha256`. Compare `ledger.sha256` and `ledger.entry_count` across reruns of the same policy to verify the opening entries and ordered tick transfers. The hash is SHA-256 over each ledger entry as compact ASCII JSON with sorted keys and a trailing LF, in ledger order. The report retains the digest and entry count while the run streams through committed batches in memory. Runtime and generated run IDs are excluded from the report. The examples are synthetic verification scenarios for the [baseline policies](AI_DESIGN.md#sl-006-baseline-policies).

## Start the frontend

From the repository root in a separate terminal, run the following commands.

```powershell
Set-Location frontend
npm ci
npm run dev
```

Open the loopback URL reported by Vite. Start the backend on `127.0.0.1:8000` as shown above. The Vite dev server forwards same-origin `/api` requests and `/ws/runs/` WebSocket upgrades to that address. Use the [local launcher](DEPLOYMENT.md#install-and-start) to serve a production build on the same origin as the API. Stop the servers with Ctrl+C.

Choose **New experiment**, name it, and set its grid, population, tick limit, seed, policy, starting resources and snapshot interval. Add resource scarcity, localized shortage, economic crisis or recovery events as needed. Use decimal text for the seed. **Save experiment** publishes an immutable v1 configuration. Select a saved experiment to review its settings, event schedule, configuration hash and normalized JSON.

Open **Laboratory**, search for an experiment, select it and choose **Run policy**. Random and Rule-based are baseline policies. The laboratory opens the queued run automatically. **Edit** saves a new revision. Use **Archive** to remove an experiment with run history from the active list, and open **Archived experiments** to find its recorded runs. **Delete** is available for entries without runs. Settings offers high contrast.

Under **Run setup**, queue a baseline directly. To run Q-learning, register a checkpoint with the storage CLI, load the catalog, and choose the checkpoint ID for the experiment population and ruleset. Select frozen evaluation or online adaptation. Adaptation requires an epsilon. The server checks checkpoint integrity and seed eligibility and displays a run ID when submission succeeds. [Checkpoint registration](DATA_MODEL.md#sqlite-repository-v1) · [API contract](API.md)

See [Testing](TESTING.md#ci-and-local-checks) for the lint, type, test and build commands and [Deployment](DEPLOYMENT.md#back-up-restore-and-upgrade) for the data copy workflow.

## Run controlled studies

For a policy comparison, queue Random and Rule-based from the same saved experiment and select both recordings in **Compare runs**. For a scarcity study, save two otherwise identical experiments with a common seed. Add a resource scarcity event to the treatment only and queue both with the same policy. Use the committed tick data from **Results** to measure the change in regeneration during the event.

Use the versioned API to create constant- and seasonal-regrowth runs or vary the per-step movement energy cost. Inspect the resulting recordings in **Laboratory** and use JSON or CSV exports for per-tick decision counts and regional food stocks. Compare runs treats changes in events, regrowth modes, or movement costs as different scenarios for automatic seed pairing. [Seasonal and travel API](API.md#seasonal-runs) · [Held-out study](../research/EVALUATION_V1.md#interpreting-the-scarcity-condition)

Previously saved guided-study runs are available in experiment history and in the comparison picker.

## Record local decisions

Open **Save Village example**. Under **Run setup**, turn on **Record agent decisions**. Choose **Selected agents**, enter `8`, and set the first and last ticks to `51` and `52`. Leave **Every N ticks** at `1`. Queue the run and open **Laboratory → Inspect decisions**. Use the range control or Previous decision to compare Harvest and Eat. **Observation and outcome** shows credits, position, food, conflicts and reward components.

Tick numbers and agent IDs start at zero. To inspect multiple agents, enter comma-separated IDs. Recording defaults off and belongs to this run only. Rule-based decisions include the matching rule. Random decisions show the uniform choice set. Frozen Q-learning includes the encoded row and legal values. Online adaptation is unsupported because its table changes.

In Laboratory, pause the map or select an agent. The inspector follows the sampled tick when available. Decision navigation can show a different tick without moving the map. **Follow map** restores alignment. On Results, open the same inspector to revisit the last recorded tick. Tab to the slider and use arrows, Home or End. An unavailable tick is never replaced by a nearby decision. Dead agents have no later choices.

Select up to 50 agents and 10,000 possible decisions. The estimate assumes 1 KiB per decision. The worker stops capture before the first batch beyond 16 MiB uncompressed per run or 128 KiB per tick. Simulation continues. Narrow the selection or increase the interval on large runs. **Settings → Decision recordings** shows stored payloads and the uncompressed budget use, excluding SQLite overhead.

After completion, failure or cancellation, use **Delete recording → Confirm deletion** to remove the trace. Metrics, snapshots and existing backups remain. Old runs cannot recover unrecorded decisions. Back up any existing store before using this build. [Upgrade procedure](DEPLOYMENT.md#back-up-restore-and-upgrade)

## Decision Replay

Choose **Decision Replay** in the experiment library or open [the local replay](http://127.0.0.1:8000/?view=decision-replay). The example is a reconstruction of the frozen SL-020 scarcity episode with seed `11557885522336586308`, grid 10 × 11 and ten agents. The run ended at zero-based tick 72. The study recorded metrics each tick. The viewer reconstructs the missing map frames from the checkpoint and checks the resulting episode against the archive.

Use the **Agent 6** shortcuts at 33, 34 and 52. The map shows the state after the action and metabolism. **Observation and outcome** shows the earlier decision inputs, intended and executed actions, any conflict and the reward components. Each agent has its own Q-table. The highest legal value wins, with stable action order for ties. The bars compare values within this decision. A zero value alone cannot tell you how often the learner encountered an action during training.

Select another agent from the menu or map. Use **Previous**, **Next**, or the slider's arrow, Home and End keys. After an agent dies, **Show last decision** returns to its final action. The other agents may continue acting.

From the root with the locked dependencies installed, verify the reconstruction and build the standalone viewer.

```sh
uv run --project backend --no-sync python research/decision_replay.py
npm --prefix frontend run build:replay
```

Open `artifacts/SwarmLab-Decision-Replay.html` directly in a browser. The file includes the recording and Village artwork. Viewing it requires no service or installation. The in-app version loads the example only when selected. The fixture is independent of user data, with no upload or import path. Use `--write` on the Python command only when intentionally regenerating the tracked fixture. See [verification details](TESTING.md#decision-replay-verification).

## Watch the Village example

From **New experiment**, choose **Save Village example**, then **Queue run** and **Open laboratory**. The preset uses seed 42, 10 rule-based agents on a 12 × 12 grid, and records every tick of its 100-tick run.

Choose agent **8** and use **Play**, **Pause** and **Next** to inspect its recording. Agent 8 rests at tick 1, harvests at tick 51 and eats at tick 52. At ticks 51 and 52, agents 3 and 8 share cell (1, 0). Repeated clicks cycle between them. [Performance measurements](PERFORMANCE.md#village-playback-measurements)

## Watch a run

Select **Open laboratory** on the run receipt. The address includes the run ID, so you can reload it or reopen the same run. The run heading and progress reflect durable server status. The world grid and inspector show the last committed sample, which can lag behind progress according to the experiment's snapshot interval and the stream's four-update-per-second limit.

The map opens in **Village**. Berry bushes show four stock bands (0, 1–3, 4–6 and 7–10 food). The striped stall marks the market. Cottages sit outside the playable area. Choose **Grid** for policy-shaped markers. Switching views keeps the inspected agent.

Use **Pause** to hold the displayed snapshot while run progress continues. **Previous** and **Next** move one recorded sample, including across gaps in sampled ticks. **Play** starts at the beginning from the latest view or resumes a paused recording. At the last sample it can replay from the beginning. **Speed** sets the presentation rate (1× is one sample per second). **Return to live** shows the latest streamed snapshot, including the final sample of a completed run. The canvas, market, alive count and agent inspector all follow the displayed sample.

In Village, the badge beside each visible villager shows its executed action at the displayed tick. Select the villager to see the matching badge and action name in the inspector. A one-cell walk plays when consecutive forward samples confirm the move direction. Across larger tick jumps the map goes directly to the sampled position and labels the two ticks. Reduced-motion preferences keep the badges and characters static. Older recordings without actions still show the village.

Choose an agent with the **Agent** selector or click its cell on the grid. A shared cell cycles through its occupants on successive clicks. The inspector reports the action and reward on the sampled tick when the run recorded them. Initial and older snapshots can still be inspected for state.

Use **Cancel run** for queued or running work. The status changes to the terminal result the server accepted and keeps any committed snapshot. If the connection drops, automatic reconnect requests the latest committed sample. Use **Reconnect** if the automatic attempts end without a connection. [Stream contract and errors](API.md#lifecycle-and-websocket)

## View and export results

In the live laboratory, select **View results**. Choose a metric and use **Inspect tick** to read the stored value and any available numerator, denominator or undefined reason. The chart leaves gaps where a measurement is undefined and keeps the target horizon visible after early termination. The coverage panel reports how many ticks and snapshots were committed and why a terminal run stopped.

Use **Download CSV** for per-tick rows or **Download JSON** for the typed document. Both include the run's configuration, provenance and displayed coverage. You can download partial and empty runs. Select **Refresh results** to see newer committed ticks or to renew the capture after a server restart. Each file has a 48 MiB limit. [Export format and coverage fields](DATA_MODEL.md#run-export-v1)

## Compare runs

Select **Add to comparison** from a run's Results page or use **Compare runs** in the main navigation. Choose saved runs by experiment name in the Reference and Candidate groups. Search by name or load more runs to find older recordings. The run number, policy, seed, and status distinguish repeat attempts. Each saved run can be used once per comparison, with up to 12 runs in each group. Choose a metric and optionally enter an analysis tick. Leaving it blank uses the final tick of the shortest planned run.

Review each run's observed coverage and outcome at the analysis tick. The seed table identifies completed matches, missing runs, incomplete outcomes and incompatible conditions. Matched differences use candidate minus reference. Their observed range describes the selected seeds. Select a run name to reopen its Results page. [Pairing and coverage rules](EXPERIMENT_PROTOCOL.md#interactive-comparison)

## Compare decisions

In a saved experiment, open **Run head-to-head**. Choose a policy on each side. Identical policies are useful for reproducibility. For frozen Q-learning choose a registered checkpoint on a supported world. Select **Run comparison** to queue both runs. Each records the first 50 agents or the entire population if smaller. The launcher uses the smallest whole stride that fits 10,000 choices per run. For different selections, record each run separately.

Alternatively, select **Compare decisions** in Laboratory or Results, or open **Compare runs → Decisions**. Add one saved run to each side. Wait for both to finish. Switch to **Outcomes** to keep the pair for metric comparisons.

- Click a map cell or select an agent. Both maps share the selection. Each map shows settled state. Expand **Observation and outcome** for the inputs that preceded a choice.
- Use the timeline arrow keys, Home and End, or play at up to eight ticks per second. Playback waits for both frames. Rewind returns to tick zero. Previous and next difference move through all four categories in tick and agent order. Several agents can differ at one tick.
- A held map shows its original tick. A missing decision stays empty. Compare terminal reasons when one run stops early. A [verified first divergence](EXPERIMENT_PROTOCOL.md#decision-comparison) may precede a later gap.

## Instruction discovery check

On 2026-12-01, [OpenAI's official guide](https://learn.chatgpt.com/docs/agent-configuration/agents-md) confirmed the startup instruction order described in [AGENTS.md](../AGENTS.md). It also documents `project_doc_max_bytes` (32 KiB by default) and configured fallback filenames. SwarmLab requires reading the linked documents explicitly. Restart in the intended directory after editing instructions. Check for overrides and the active project root if a new session loads unexpected instructions.
