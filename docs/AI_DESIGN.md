# AI and policy design

The master plan specifies interchangeable random, heuristic and tabular Q-learning strategies. The [world specification](SIMULATION_SPEC.md) owns action order and physical rules. [ADR 0003](decisions/0003-learning-and-checkpoints.md) records the accepted policy interface, learning rules and checkpoint contract.

## SL-006 baseline policies

Both v1 baselines use the [typed policy interface](#policy-interface-v1) and retain their SL-006 action choices, random streams, and CLI reports. The scheduler owns enforcement, conflict resolution and world transitions.

The random baseline samples uniformly from the legal actions with `Random.choice`. Each agent owns an RNG v1 stream named `policy/random/v1/agent/<id>`, derived from the root seed and decimal stable agent ID. A new run starts fresh streams, independent of spawning, patch initialization and scheduling.

The heuristic applies the following rules in order and skips unavailable actions.

1. Eat at energy 50 or lower.
2. Harvest, then buy, when carrying fewer than 3 food units.
3. Work when holding fewer than 5 credits.
4. Sell when carrying more than 5 food units.
5. When carrying fewer than 3 food units, move to a cardinal neighbor with patch food available.
6. When holding fewer than 5 credits and outside the market's service range, take a move that reduces Manhattan distance to the market.
7. At energy 50 or lower, if eating, harvesting and buying are unavailable, take the first legal move.
8. Rest if legal, otherwise wait.

Choose north, east, south, then west when several moves satisfy the same rule. The heuristic uses no random draws. [Development](DEVELOPMENT.md#run-a-headless-baseline) shows how to run both policies on identical initial conditions.

## Policy interface v1

`Policy` is a structural interface in `swarmlab.simulation.policy`. `act(observation, legal_actions)` receives the immutable agent state, tick, food in the current cell, food and positions of in-bounds cardinal neighbors, and market position and balances. The `ActionMask` is a tuple in stable action order. `PolicyActionError` identifies an action outside the mask. Each policy owns its RNG and learned state separately from physical state.

`PolicyEpisode` starts from a fresh simulation and calls `reset(seed)` once with an unsigned 64-bit policy seed. Reset reseeds decision streams and clears episode-local state while preserving learned values. `export_state()` snapshots learned policy data, and `import_state(state)` validates and restores it. The baselines expose empty learned state. The Q learner also exposes byte-exact table hooks for checkpoints.

When enabled, `learn(transition)` receives the previous observation and mask, intended and executed action IDs, conflict reason, reward components, and the next decision observation and mask or a terminal reason. A reward function can inspect the staged tick result, including the ledger and survival state. Without a reward function, the component tuple is empty. Q-learning updates the action it intended, including when revalidation turned it into wait.

Nonterminal transitions wait for the next pre-action snapshot after regeneration and job reset. The episode delivers all pending transitions before calling `act` for that tick. Death and time-limit transitions are delivered at the end of the resolving tick with an empty next mask and no next observation. A run ending in extinction yields death transitions for the agents that died. Death takes precedence for an agent that dies at the time limit. With `learning=False`, the episode calls only the decision hooks during ticks. See [tick timing](SIMULATION_SPEC.md#sl-007-policy-transitions).

A failed decision, reward function or learning callback prevents the staged physical tick and ledger from committing. The episode then rejects further steps because its policy callbacks may already have advanced policy state. An episode also rejects a simulation advanced outside its own step sequence, so a transition always describes consecutive decisions.

Q-learning encodes the shared typed observation into a compact discrete key. The full observation may expose local cells and market distance for heuristic navigation without adding those dimensions to the initial Q table.

## Q encoding v1

| Field | Buckets in row-index order |
| --- | --- |
| Energy | 1–25, 26–50, 51–75, 76+ |
| Carried food | 0, 1–2, 3+ |
| Nearby harvestable food | Sum across own and cardinal neighboring cells. 0, 1–4, 5+. |
| Money | 0–2, 3–9, 10+ |
| Market proximity | Market present and Manhattan distance at most 1, outside service range or market absent |

This yields 216 states. Encode each bucket as a zero-based index in the order shown and combine them in row-major order with market proximity changing fastest. `QLearningPolicy` allocates one independent zero-initialized float32 table of 216 rows and eleven columns per stable agent ID. Columns follow the world action order. For 100 agents the raw arrays use 950,400 bytes (~0.91 MiB), an analytical estimate excluding overhead.

## Masked Q-learning v1

```text
Q[s,a] += alpha * (target - Q[s,a])
target = r + gamma * max(Q[s_next,a_next] for legal a_next)
target = r at terminal
```

The implementation uses the equivalent blend `(1 - alpha) × Q[s,a] + alpha × target` before storing the result as float32. At alpha 1, this preserves the target even when the old value is much larger.

Use alpha 0.1 with a valid range of `(0, 1]`, gamma 0.95 in `[0, 1]`, and initial training epsilon 1.0 in `[0, 1]`. `set_epsilon` adjusts exploration while retaining learned values. Each agent uses RNG v1 stream `policy/q-learning/v1/agent/<id>`. Exploration samples uniformly from the legal mask. Greedy decisions break ties by stable world action order. `frozen=True` uses greedy decisions and leaves learned tables unchanged when receiving transitions.

Use `QLearningPolicy` with `PolicyEpisode` and a `QLearningReward` initialized with the run's configured energy cap. Run with `learning=True` to deliver updates. In-memory state hooks carry algorithm, encoding and reward versions, action order, and the dense table for each agent ID. Import validates every table's shape and finite float32 range before replacing learned state.

## Reward v1 per acting tick

| Component | Value in reward units |
| --- | --- |
| Survival | +1 if alive after metabolism. |
| Energy | `0.1 × (energy_after - energy_before) / energy_cap`. |
| Food use | +0.05 per food unit consumed when starting energy is ≤ 90% of the cap. |
| Economy | `0.02 × clamp(earned_delta, -5, 5)`, with credit delta from executed work/trade only. |
| Death | −10 once when the agent dies. Time-limit termination adds zero. |

The reward function reads executed transfers from the staged ledger. Account for food consumption and signed credit changes from work, buy and sell. Death settlement and transactions by other agents contribute zero to the economic component. The transition retains all five named components and the conflict outcome. The Q update uses the sum of those components. Examine reward ablations and outcome tradeoffs such as hoarding and large wealth differences in later experiments.

## Training and evaluation

The SL-009 Python API in `swarmlab.simulation.training` creates a new market simulation per training episode and resets policy RNGs with that episode's root. The same learner retains its independent tables by agent ID. Schedules accept 1–1,000 distinct training roots under [ADR 0011](decisions/0011-extended-training.md). The default ordered manifest uses roots `0` through `19`. Training interpolates epsilon from `1.0` to `0.05` over the manifest, or uses the starting value for one episode. Admission checks the configured horizon against a limit of 5,000,000 agent-ticks per training schedule. A complete run returns an immutable checkpoint and episode reports with the seed, epsilon, terminal status and action digest.

Pass a compatible checkpoint to `evaluate()` to run a fresh learner with epsilon zero and transition delivery disabled. The runner compares all table bytes after the episode. The same call with a `BaselinePolicy` pairs random or heuristic evaluation on the same root and scenario, with an identical initial-state hash. `adapt()` runs an explicitly labeled learning condition from a private copy of the tables and reports its seed, epsilon, and input and final table digests. Declare the held-out group up front for automatic evaluation and adaptation seed separation. If you leave that group empty, keep any later evaluation roots separate from adaptation in your experiment manifest.

Checkpoints store completed training schedules for evaluation or adaptation. Independent learning faces nonstationarity and partial observability. Convergence and superiority to heuristics are empirical questions. See the [checkpoint schema](DATA_MODEL.md#checkpoint-v2), [headless example](DEVELOPMENT.md#train-and-evaluate-q-learning) and [experiment protocol](EXPERIMENT_PROTOCOL.md).
