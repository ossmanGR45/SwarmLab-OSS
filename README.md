# SwarmLab · Learning Dynamics

**How much does longer training help?** In 30 fresh simulated worlds, survival at tick 100 rose from **0.73% after 20 episodes to 63.38% after 1,000**. The rule-based policy reached 96.67%. [Read the study](research/TRAINING_BUDGET_RESULTS_V1.md) or [download the charts and 100 trained models](https://github.com/ossmanGR45/SwarmLab-OSS/releases/download/v1.2.0/SL-039-review.zip).

SwarmLab is a local multi-agent simulation lab. Run two policies on the same seed, rewind to the first different choice and inspect what each agent saw, which moves were legal and how the world responded.

[![Watch the 42-second head-to-head demo. Agent 0 waits under Rule-based and moves north under Random.](docs/demo/comparison.png)](https://github.com/ossmanGR45/SwarmLab-OSS/releases/download/v1.2.0/head-to-head.mp4)

**[Download the local lab](https://github.com/ossmanGR45/SwarmLab-OSS/releases/download/v1.2.0/SwarmLab-1.2.0-local.zip)** · [Watch the demo](https://github.com/ossmanGR45/SwarmLab-OSS/releases/download/v1.2.0/head-to-head.mp4) · [Captions](docs/demo/head-to-head.srt) · [Try the offline replay](#try-it-without-installing-anything) · [Build from source](#run-locally)

The ZIP includes the browser app. Install with Python 3.14 and uv using the [quick start](docs/DEPLOYMENT.md#install-the-local-zip). **Upgrading from v1.0.0?** [Back up first](docs/DEPLOYMENT.md#back-up-restore-and-upgrade). Opening a store upgrades it to schema 3. The old app cannot reopen that copy.

## Try a head-to-head run

What changes when two agents see the same village and choose different actions?

1. Choose **Save Village example → Run head-to-head → Run comparison**. Keep Rule-based and Random.
2. Open **First divergence**. At tick 0, Agent 0 waits under Rule-based and moves north under Random. Compare the legal actions below each map. Press the right arrow on the timeline to see what each agent observes next.
3. Jump to tick 57. The Random run has ended in extinction. Rule-based continues. Switch to **Outcomes** to compare survival on the same pair.

This is one seeded example. The viewer shows which decisions differed and when. It cannot establish which choice caused extinction. [Explore the comparison controls](docs/DEVELOPMENT.md#compare-decisions) or [read the comparison engine](backend/src/swarmlab/api/decisions.py).

The [comparison engine](backend/src/swarmlab/api/decisions.py) checks every living agent from tick zero before it calls a difference the first divergence. With gaps, the [viewer](frontend/src/DecisionComparison.tsx) labels the earliest observed difference. [See the coverage rules](docs/EXPERIMENT_PROTOCOL.md#decision-comparison).

## Try it without installing anything

**Agent 6 died with food in its inventory.** In this separate frozen Q-learning study, it had 19 chances to eat and chose Rest every time. [Watch the original walkthrough](docs/demo/agent-6.mp4) · [Captions](docs/demo/agent-6.srt)

Download the [replay ZIP](https://github.com/ossmanGR45/SwarmLab-OSS/releases/download/v1.2.0/decision-replay.zip), extract it and open `SwarmLab-Decision-Replay.html` in a browser. The file includes the village, ten agents and all 73 ticks of one reconstructed episode. It works offline. You can also [build it from source](docs/DEVELOPMENT.md#decision-replay).

1. Choose **33 · Harvest**. Agent 6 picks up one unit of food.
2. Step to **34 · Rest**. Eating is legal. Compare its Q-value with Rest, then open **Observation and outcome**.
3. Jump to **52 · Last decision**. Energy has fallen from 19 to 1. Which inputs changed? Which Q-table row did the agent use?

## How one decision works

The clue is one line in [`encode_observation`](backend/src/swarmlab/simulation/q_learning.py#L29-L47).

```python
energy = bisect_left((25, 50, 75), agent.energy)
```

The policy groups energy levels 1 through 25 together. The other four inputs stayed in their respective buckets too. For 19 consecutive decisions, Agent 6 looked up **row 35** in its own frozen table.

| Legal action at tick 34 | Estimated return |
| --- | ---: |
| Rest | 0.1196 |
| Move west | 0.1194 |
| Wait | 0.0998 |
| Move south, Harvest, Eat | 0.0000 each |

The [policy](backend/src/swarmlab/simulation/q_learning.py#L98-L117) takes the highest value among legal actions. The [scheduler](backend/src/swarmlab/simulation/scheduler.py#L162-L247) resolves everyone's choices, then charges two energy per tick. Rest restores only one. At tick 52, the agent spent its last unit.

That explains the choice. **Why did training give Eat a value of zero here?** To tell an unvisited action from one that learned a value near zero, the [food audit](research/FOOD_RESULTS_V1.md) traced training visits and updates.

Follow the implementation from [immutable observations](backend/src/swarmlab/simulation/policy.py) through [reward accounting](backend/src/swarmlab/simulation/rewards.py) to the [Python replay generator](research/decision_replay.py) and [React inspector](frontend/src/DecisionReplay.tsx). The [simulation core](docs/ARCHITECTURE.md) runs independently of the browser and database.

## Did training help?

The [five-budget study](research/TRAINING_BUDGET_RESULTS_V1.md) compared 20, 50, 100, 500 and 1,000 episodes with 20 independent training replicates per budget. The largest gain came between 100 and 500. At 500 episodes 62.87% survived. The difference from 500 to 1,000 was uncertain. Longer schedules also extended exploration. The study used no shocks.

### Original scarcity study

The trained agents lasted longer on average. At the 100-tick horizon, the primary difference in survival between trained and untrained agents was **0 percentage points**.

| Policy | Average share alive across 100 ticks | Alive after 100 ticks |
| --- | ---: | ---: |
| Rule-based | 99.07% | 292 of 300 |
| Trained Q-learning, frozen | 59.06% | 0 of 300 |
| Random | 45.47% | 0 of 300 |
| Untrained Q-learning, greedy | 33.00% | 0 of 300 |

These are the scarcity results for **30 matched starting worlds**, each with ten agents per policy. Food stopped regrowing for ticks 30–39. Removing that shock left every survival path unchanged. The study covers one checkpoint in a synthetic economy. Agent 6 is a case selected for inspection after evaluation.

[Study design](research/EVALUATION_PROTOCOL_V1.md) · [Results and uncertainty](research/EVALUATION_V1.md) · [Raw measurements](research/evaluation-v1/raw.jsonl.gz) · [Frozen checkpoint](research/evaluation-v1/checkpoint.json)

## Reproduce the decision

Already have a checkout? Start at `uv sync` in the project root. For a fresh copy, run

```sh
git clone https://github.com/ossmanGR45/SwarmLab-OSS.git
cd SwarmLab-OSS
```

With [Python 3.14 and uv](docs/DEVELOPMENT.md#toolchain), run these commands in PowerShell or Bash.

```sh
uv sync --project backend --locked --no-dev
uv run --project backend --no-sync python research/decision_replay.py
```

Look for **Verified 73 ticks, seed 11557885522336586308**. The script reconstructs the 10 × 11 world and checks the starting state, ordered actions, survival counts, final state and bundled recording. To reproduce the full 240-episode study, follow the [archived procedure](research/EVALUATION_V1.md#provenance-and-reproduction).

## Run locally

**[Download SwarmLab v1.2.0](https://github.com/ossmanGR45/SwarmLab-OSS/releases/download/v1.2.0/SwarmLab-1.2.0-local.zip)** to skip the frontend build. You’ll need Python 3.14 and uv. Follow the [ZIP installation guide](docs/DEPLOYMENT.md#install-the-local-zip) or continue below to build from source. [Release notes](docs/releases/v1.2.0.md)

To build your own experiments, continue from the repository root with [Node.js 24.22.3 and npm 11.19.1](docs/DEVELOPMENT.md#toolchain). SwarmLab runs on a CPU without a cloud account, GPU or paid API.

```sh
npm --prefix frontend ci
npm --prefix frontend run build
uv run --project backend --no-sync swarmlab-lab
```

Open [the local lab](http://127.0.0.1:8000/). Experiments and recordings stay on your machine. Stop the server with **Ctrl+C**. [Setup, backups and upgrades](docs/DEPLOYMENT.md)

### Try the Village example

Change just the policy. This separate **12 × 12** example uses seed **42** and no shock.

1. In **Experiments**, choose **Save Village example** → **Queue run** → **Open laboratory**. Follow Agent 8 as it harvests at tick 51 and eats at tick 52.
2. In **Laboratory**, reopen **Village example**, set **Run policy** to **Random** and queue the second run.
3. In **Compare runs**, add Rule-based as the reference and Random as the candidate. Choose **Compare**. Find the first tick where survival differs.

### Inspect your own decisions

In the Village example, turn on **Record agent decisions** before queuing. Select Agent 8 and ticks 51–52. Open **Laboratory → Inspect decisions** and compare why it harvested at 51 and ate at 52. The same inspector is available in Results. [Recording, limits and deletion](docs/DEVELOPMENT.md#record-local-decisions)

Historical runs retain their original samples. Only new recordings can show the decisions between them.

### Run without a browser

After the backend setup, these two commands run the same example headlessly.

```sh
uv run --project backend --no-sync swarmlab --policy heuristic --seed 42 --width 12 --height 12 --population 10 --ticks 100
uv run --project backend --no-sync swarmlab --policy random --seed 42 --width 12 --height 12 --population 10 --ticks 100
```

Check that `initial_state_sha256` matches. For this seed, `measurements.surviving_agents` was 10 under fixed rules and 0 under Random. Try a different seed in both commands to see how much this one example generalizes.

## Contributing

A good first contribution is a test that makes the row 35 puzzle easy to understand. Start with [the observation helper and boundary tests](backend/tests/test_q_learning.py). Can you construct two observations with different energy levels that encode to 35, then cross the threshold with one more unit? [Run the focused test and propose a change](CONTRIBUTING.md#your-first-contribution).

The next research question is [whether agents need to distinguish food here from food nearby](planning/BACKLOG.md#sl-040--observation-encoding-experiment).

[Roadmap](ROADMAP.md) · [Backlog](planning/BACKLOG.md) · [Project status](planning/STATUS.md) · [Training guide](docs/DEVELOPMENT.md#train-and-evaluate-q-learning) · [Tests](docs/TESTING.md) · [Code of conduct](CODE_OF_CONDUCT.md) · [Security](SECURITY.md)

### Working with a coding assistant

Ask “What’s next?” or name a backlog item. The [agent instructions](AGENTS.md) explain how to use the [handoff](planning/HANDOFF.md).

## License

Copyright 2026 Othman. SwarmLab’s original code, documentation, artwork, demo and research materials are licensed under [Apache-2.0](LICENSE). See the [project notice](NOTICE) and [third-party browser notices](frontend/public/THIRD_PARTY_NOTICES.txt).
