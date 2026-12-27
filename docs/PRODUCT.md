# Product requirements

SL-001 adopts the assignment and governance gate. The scope below comes from the owner-supplied [master plan](MASTER_PLAN.md), whose product specification is proposed. Preserve its MVP constraints while obtaining approval for open design choices. [Architecture decisions](decisions/README.md) track candidate defaults.

## MVP outcomes

| User story | Acceptance evidence |
| --- | --- |
| As a student, I can create a small artificial society and run it again under the same conditions. | The builder validates dimensions, population, ticks, seed, policy and event schedule. A saved configuration and recorded versions reproduce deterministic measurements under the supported environment. A headless entry point works independently. |
| As a researcher, I can compare random, rule-based and Q-learning policies. | Each policy uses the common action contract. The comparison aligns valid measurement series and records matched starting conditions, held-out seeds, policy/checkpoint versions and uncertainty. |
| As an operator, I can watch, inspect and cancel a run. | Canvas shows sampled grid, resources, agents and market. Inspectors show descriptive state and recent action/reward. Progress survives reconnect, and cancellation reaches a durable terminal status. |
| As an analyst, I can export and audit what was measured. | CSV and JSON export versioned configuration, provenance and available measurements. Failures, incomplete runs and undefined data remain identifiable. |

## Scope

Use a configurable 2D grid with renewable food, currency, harvesting and consumption, work and basic trade. Support environmental shocks, baseline policies, trained Q-learning checkpoints, live laboratory, results, comparisons and local resource limits. The interface includes an experiment library, builder, policy/checkpoint controls, laboratory, results, comparisons and local compute/storage settings. Settings shows the effective server limits. The builder controls each experiment's duration and sampling interval within those limits.

The workspace navigation opens Experiments, Laboratory, Compare runs, and Settings. Guided study records are accessible through experiment and run history.

The UI must distinguish empty, loading, running, failed, completed and cancelled states. Provide keyboard-accessible controls, textual state summaries, and markers that remain distinguishable without color. Keep sampling independent of UI frame rate. An accessible textual agent inspector accompanies the visual grid.

## Experiment library and builder

The library lists saved configurations from the local API. The builder accepts grid size, population, tick limit, seed, policy, starting energy and credits, snapshot interval and the four v1 event types. Seeds retain all unsigned 64-bit digits. Saving publishes a versioned configuration with an identity hash. The review screen shows the normalized settings and event schedule. Server field errors appear beside the relevant controls when the API identifies the field or relationship.

Experiment details open the prefilled builder for edits. Saves create a new library revision. Experiments with no history can be deleted, while Archive keeps recorded results available through the library's history. Active and queued runs block removal.

The Laboratory starts at experiment selection and offers the existing policies in Run setup. Random and Rule-based use baseline evaluation. Q-learning offers frozen or adaptive evaluation with a registered checkpoint. A policy chosen for a run is stored with its immutable configuration. Event descriptions appear in the builder and saved schedule. Main navigation supports keyboard access and preserves experiment selection on reload. Settings offers a browser-local high-contrast preference.

Operators can save the fixed Village example from the builder. Its 100-tick recording samples every tick for action inspection. Run setup submits a saved experiment. Q-learning uses a registered checkpoint selected by ID and offers frozen evaluation and online adaptation. The server checks run eligibility and returns the submitted run ID. [Builder workflow](DEVELOPMENT.md#start-the-frontend)

## Decision Replay

The Experiments and Laboratory sidebars link to a read-only, bundled example. The same viewer can run as a self-contained HTML file. It reconstructs one frozen SL-020 scarcity episode and opens at Agent 6, tick 34. Users can follow any of the ten agents, change map view, play, pause, step and seek by keyboard. The map depicts the committed outcome. The decision inspector separates the observation and ranked legal actions from execution, conflict, reward and death settlement. A dead agent has no later decisions.

The example has no server dependency or trace import. Existing recordings retain their original snapshot evidence. For new runs, users can [record decisions](DEVELOPMENT.md#record-local-decisions) for selected agents and ticks. Laboratory and Results share the inspector. Settings shows storage use. A confirmed deletion removes only decision evidence. [Compare decisions](DEVELOPMENT.md#compare-decisions) links two recorded runs by tick and agent. A head-to-head launch shares one saved experiment and records both policies.

## Live laboratory and inspector

Open the laboratory from a submitted run or reopen its run URL. Village and Grid share the sampled world and selected agent. Village renders ID-based characters, berry bushes, a market stall and decorative cottages beyond the world boundary. The grid uses the latest committed snapshot, paints food stock by patch, and shows the market and agent positions. Agent policy and death use distinct shapes as well as color. The market panel reports food, credits and remaining jobs. Use the native agent selector with a keyboard or click an occupied cell to inspect an agent. On a shared cell, repeated clicks cycle through its agents. The inspector shows position, resources, age, policy and the measured action and reward from the sampled tick when available.

Village characters display recorded action badges. Walking uses consecutive forward samples with a matching executed move. Tick jumps are labeled and reduced-motion preferences show static poses. Recorded playback reads ordered snapshot pages for active and completed runs. Both views and their inspectors follow the same playback cursor. Run progress and cancellation continue to reflect current server state while playback is paused or playing. The progress display counts committed ticks separately from sampled snapshots. When the stream drops, the view keeps the latest sample, tries to reconnect, and offers a manual reconnect if those attempts fail. Cancellation reports the server's durable decision, including completion if it won the race. [Run workflow](DEVELOPMENT.md#watch-a-run)

## Results and comparison

Results charts use committed measurements and preserve coverage and stop reasons in versioned exports. The comparison screen aligns runs on shared ticks and shows each run's coverage beside seed-pair diagnostics and descriptive summaries. [Operator workflow](DEVELOPMENT.md#compare-runs)

Basic trust and sampled replay are stretch goals. Neural training, required LLM calls, 3D, distributed execution, complex supply chains, taxation, multi-tenancy and public hosted execution are excluded from the MVP. The platform studies synthetic scenarios. See [Roadmap](../ROADMAP.md) for later releases and [Backlog](../planning/BACKLOG.md) for acceptance gates.
