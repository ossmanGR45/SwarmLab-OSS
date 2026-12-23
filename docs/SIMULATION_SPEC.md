# Simulation specification

The master plan requires a seeded grid, explicit sources and sinks, eleven actions and a monotonic survival count. Under [ADR 0002](decisions/0002-world-and-economy.md), the owner accepted world ruleset v1 for the grid, food patches, agents, scheduler and economy, and event ruleset v1 for scheduled shocks. Ranges and resource budgets remain subject to profiling.

## World, units and initialization

| Quantity | Default and rule |
| --- | --- |
| Grid | 20 × 20 cells, each dimension 10–100 inclusive. Integer zero-based coordinates with origin at the northwest. Bounds have no wraparound. |
| Root seed | 42, allowed 0 through `2^64 - 1`. Persist and transport it as a base-10 string. |
| Food | Whole units. Patches cover 20% of non-market cells rounded down, with a minimum of one. Sample unique cells uniformly from a stable coordinate order. Each starts with 5 food units before tick 0, capacity 10 units and base regeneration 1 unit per tick. Other cells produce zero. |
| Reserved market cell | `(width // 2, height // 2)`. |

### SL-003 implementation

`swarmlab.simulation.world.WorldConfig` takes integer `width`, `height` and `root_seed`. It rejects out-of-range values, booleans and non-integer types. Future storage and transport adapters represent the in-memory integer seed as a decimal string. `World` validates the coordinates of food queries. An in-bounds cell without a patch reports zero patch food, including the reserved market cell.

RNG v1 derives each stream seed by hashing the ASCII prefix `swarmlab/rng/v1` followed by a zero byte, the root seed as eight unsigned big-endian bytes, then the UTF-8 stream namespace. Interpret the SHA-256 digest as a big-endian integer and seed CPython 3.14's `random.Random` (MT19937). For patch placement, use `random.Random.sample` with the namespace `world.food-patches` and non-market candidates in row-major order (increasing `y`, then `x`). Expose selected cells in that same row-major order. The same world configuration and versions reproduce the initial state on supported platforms. A fixed-seed fixture pins the v1 layout and detects changes in the runtime's sampling behavior.

`World.regenerate_food()` advances patch stocks by one regeneration step and returns the total units produced. It saturates at capacity and touches only patch cells. `World.patches` is a read-only view of current patch stocks. Copy it at a tick boundary when a retained snapshot is needed.

### Agent and run configuration

| Quantity | Default and rule |
| --- | --- |
| Population and duration | 50 agents, allowed 10–500. 1,000 ticks, allowed 100–10,000. Tick indices are 0 through duration minus one. Agents may share any cell, including the reserved market cell. |
| Agent state | Stable ID, position, energy, food inventory, money, age in ticks, alive flag, policy type, cumulative reward and action count. Spawn positions are independently sampled uniformly from all cells. Initial food 0, capacity 10, initial energy 100, money 50, age and counters 0. |

`AgentConfig` validates integer values and rejects booleans. The energy cap is a positive integer (default 100). Starting energy is between 1 and the cap, and initial money is a nonnegative whole credit amount. Assign zero-based agent IDs in creation order. The `agents.spawn` RNG v1 stream draws one index uniformly from the full grid for each ID, with replacement. Map the index to a coordinate in row-major order. The policy label starts unset and cumulative reward starts at zero.

### Market state

Market food starts at 100 units with capacity 200. The shared treasury starts at 1,000 integer credits. Trade and work are available on the market and cardinal neighbors. The sum of initial agent credits and the treasury is the closed currency supply.

## Actions and economy

The stable action order is `move_north`, `move_east`, `move_south`, `move_west`, `harvest`, `eat`, `work`, `buy`, `sell`, `rest`, `wait`. Terminal agents take no actions. Every living agent can wait.

| Action | Legal when | Atomic effect when executed |
| --- | --- | --- |
| Move | Destination is in bounds | Move one cell and spend 1 extra energy. |
| Harvest | Current patch has food and agent has capacity | Transfer 1 food unit from patch to inventory. |
| Eat | Agent has food and energy below cap | Consume 1 food and add 10 energy, capped at the energy cap. |
| Work | Agent is within market range, a job remains and treasury can pay | Use one job and transfer the wage from treasury to agent. Base terms are 5 jobs per tick and 2 credits per job. |
| Buy | Within market range, stock is available, agent can pay and has capacity | Transfer 1 food to the agent and the effective buy price to the treasury. Base price is 3 credits. |
| Sell | Within market range, agent has food, market has room and treasury can pay | Transfer 1 food to the market and the effective sell price from the treasury to the agent. Base price is 2 credits. |
| Rest | Agent is below energy cap | Add 1 energy capped at the cap. |
| Wait | Agent is alive | Record the action with no immediate state change. |

On each tick, living agents age by one and lose 2 energy to metabolism after the action. Clamp energy to zero. Agents with zero energy are dead and keep their last position for history. Rest slows energy loss and cannot sustain an agent alone.

The shared treasury funds work and market purchases from agents. Buys credit the treasury. Upon death, move remaining food to the spoilage sink and transfer remaining money to the treasury once. Settlement follows all actions for that tick.

Use a balanced food ledger across patch, market, agent and environment accounts. Initialization and regeneration are food sources. Eating and death spoilage are sinks. The total present food at a tick boundary equals initial stock plus regeneration minus consumption and spoilage. Currency in living-agent balances plus treasury equals the initial supply. Death and action effects must be transactional. Inventories, balances and job capacity stay nonnegative. Track scheduled intent, executed action and conflict outcomes separately.

### SL-005 implementation

`Simulation.with_market()` creates the headless world with the v1 market and ledger. It accepts `WorldConfig` and `AgentConfig` and uses the configured agent energy cap for eating. `Snapshot.market` exposes immutable food stock, treasury credits and remaining jobs. The scheduler regenerates patch food and resets jobs before it takes the shared decision snapshot. It rechecks stock, inventory, jobs and balances in seeded resolution order. A failed recheck records wait and produces no transfer entries for that intention.

Read `Simulation.initial_ledger` once for opening balances and `TickResult.ledger` after each successful tick. The tick batch orders regeneration by patch position, action transfers by execution order, and death settlement by agent ID. The core retains the opening entries and a single tick of market transfers. Collecting a complete history or writing it to storage belongs to the caller. See the [ledger schema](DATA_MODEL.md#domain-ledger-v1).

## Scheduler and events

### SL-004 implementation

`swarmlab.simulation.scheduler.Simulation.step` regenerates patch stock on a staged world and passes a shared immutable `Snapshot`, the current agent and the ordered legal actions to the decision callback. Only living agents are called, in ascending agent-ID order. Without an economy adapter, the mask enables bounded movement, rest below the cap, and wait. The economy adapter can enable economy actions and must return updated economy state without mutating previous state.

RNG v1 shuffles the living IDs with a fresh `scheduler.order/<tick>` stream, with the decimal tick index in the namespace. Revalidate each intention as it executes. If an earlier action blocked it, execute wait and record both action IDs and the reason. Apply metabolism after all actions. Record newly deceased agent IDs in ascending order and invoke the economy death hook once for each. Each agent that acted increments its action count, including waits after a conflict. Extinction stops the run. The time limit also stops the run and leaves survivors alive.

`TickResult` reports the zero-based tick index, regenerated food, outcomes in resolution order, new deaths and the post-action snapshot. A snapshot's tick is the number of completed ticks. Invalid callback decisions raise `PolicyActionError` before any effects commit. Each successful tick commits the staged world, agent state and economy state together.

### SL-007 policy transitions

The scheduler prepares one pre-action snapshot and all living agents' legal masks after regeneration and the market job reset. [PolicyEpisode](AI_DESIGN.md#policy-interface-v1) builds immutable typed observations from those inputs. In learning mode it supplies the next observation and legal mask to each pending nonterminal transition before choosing any actions for the new tick.

Resolve intentions, apply metabolism, and settle deaths before evaluating rewards or delivering terminal transitions. Death and time-limit transitions have no next observation or legal action. The staged physical state and ledger commit after the enabled policy hooks return successfully.

### Full tick lifecycle

1. Calculate active event modifiers for the tick, then restore baseline parameters implicitly when the active set changes.
2. Regenerate each patch by `min(free_capacity, floor(base_rate × effective_multiplier))`. Reset jobs to the effective job capacity for the tick.
3. Build a shared pre-action snapshot, observations and legal-action masks for all living agents. In learning modes, complete pending transitions using these next observations before requesting decisions.
4. Collect intentions in stable agent-ID order with separate policy streams. Resolve in an independently seeded permutation. Revalidate shared resources at execution (stock, patch food, funds, jobs). Convert an intention invalidated by an earlier action into a recorded wait with a conflict reason. An action outside the original mask is a policy error.
5. Execute transfers, apply metabolism and death, then compute reward and terminal transitions. Learn immediately on terminal transitions in learning modes. Defer nonterminal transitions until the next decision snapshot to include its event and regeneration effects. Record the measurements and sampled state after the tick.

Use independent random streams for initialization, scheduling and per-agent policies. Record the derivation version and stream namespace. Stable iteration and seed-derived permutations limit persistent first-agent advantage. Stop after the configured duration or when all agents die. The time limit ends the finite-horizon episode without a death penalty for survivors. A cancelled run retains its last committed tick and is handled by the runner.

### SL-010 environmental shocks

Pass `events=()` or a tuple of up to 32 `ScheduledEvent` records from `swarmlab.simulation.events` to `Simulation.with_market()`. The ID must be unique per run and contain 1–64 ASCII letters, digits, dots, underscores or hyphens. The trigger is a zero-based integer within the run. Duration is an integer from 1 through 10,000 ticks. The active interval is `[trigger, trigger + duration)`, clipped by the run horizon or extinction. `TickResult.active_event_ids` is a sorted tuple for the tick that committed.

| Event kind | Modifier |
| --- | --- |
| `scarcity` | Global patch regeneration factor in `[0, 1]`. |
| `recovery` | Global patch regeneration factor in `[1, 4]`. |
| `localized_shortage` | Patch regeneration factor in `[0, 1]` inside `Region(x_min, y_min, x_max, y_max)`. Both upper bounds are exclusive. The rectangle must be nonempty with `0 ≤ x_min < x_max ≤ width` and `0 ≤ y_min < y_max ≤ height`. |
| `economic_crisis` | `MarketFactors` with independent `buy_price`, `sell_price`, `wage` and `jobs` factors in `[0, 4]`, each defaulting to 1. Requires a market economy. |

Only localized shortage takes a region. `Multiplier(numerator, denominator)` represents an exact ratio with integer components from 0 through 1,000 and 1 through 1,000 respectively. Multiply the active factors per target, including any regional factors that apply to the patch, cap the product at 4 and round down once after multiplying by the baseline. A `1/2` scarcity alone makes a one-unit base rate zero. A `3/4` scarcity overlapping `3/2` recovery leaves it at one whole unit. The patch capacity and existing patch locations still apply. Effective wage and sell price have a floor of 1 credit. Effective buy price has a floor equal to the effective sell price. Jobs may be zero and have a maximum of 20.

Market legality, conflict rechecks and transfers use the same effective terms for the full tick. The ledger records actual regeneration and credit transfers. At event end the next tick recomputes terms from the baseline and any events still active. Patch stocks, market balances and ledger history carry forward. Event timing uses no RNG draws and an empty schedule reproduces existing seeded runs. Compare paired runs using the same authored schedule and record event ruleset version `1` separately from the world ruleset version.

For example, `ScheduledEvent("drought", EventKind.SCARCITY, 300, 20, Multiplier(1, 2))` suppresses regeneration during ticks 300 through 319 in a run that reaches tick 320. With no other modifier, the baseline rate resumes at tick 320. The [accepted decision](decisions/0002-world-and-economy.md#sl-010-event-ruleset-v1) also records the validation and restoration rules.

## World ruleset v2 · Seasonal research configuration

An explicit headless configuration supports constant or alternating east/west seasonal regrowth. Each patch accumulates fractional production below capacity and spends only whole units. Existing v1 experiment records and checkpoints retain their original world rules contract. See the [ODD decision](decisions/0007-seasonal-regrowth.md) for exact timing, region boundaries, event composition and credit rules and the [paired study](../research/SEASONAL_PROTOCOL_V2.md) for analysis.

## World ruleset v3 · Travel energy

See [ADR 0008](decisions/0008-travel-energy.md) for affordability, action order, movement energy, and the Learn pair.
