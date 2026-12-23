from collections import Counter
from dataclasses import replace
from random import Random

import pytest

from swarmlab.simulation.agents import Action, AgentConfig, AgentState
from swarmlab.simulation.economy import MarketEconomy, MarketState
from swarmlab.simulation.ledger import (
    Account,
    AccountKind,
    Commodity,
    LedgerEntry,
    LedgerReason,
)
from swarmlab.simulation.scheduler import PolicyActionError, Simulation, Snapshot
from swarmlab.simulation.world import (
    SEASONAL_WORLD_RULESET_VERSION,
    World,
    WorldConfig,
    WorldView,
)


def test_known_harvest_and_eat_transfers() -> None:
    world = World(WorldConfig())
    patch = next(iter(world.patches))
    initial_stock = world.food_at(patch)
    agent = AgentState(id=3, position=patch, energy=47, money=8)
    economy = MarketEconomy(energy_cap=50).begin_tick(2)

    economy, agent = economy.apply(agent, Action.HARVEST, world)
    assert agent.food == 1 and world.food_at(patch) == initial_stock - 1
    economy, agent = economy.apply(agent, Action.EAT, world)
    assert agent.food == 0 and agent.energy == 50 and agent.money == 8
    account = Account(AccountKind.AGENT, agent.id)
    assert economy.entries == (
        LedgerEntry(
            2,
            Action.HARVEST,
            Commodity.FOOD,
            1,
            Account(AccountKind.PATCH, patch),
            account,
        ),
        LedgerEntry(
            2, Action.EAT, Commodity.FOOD, 1, account, Account(AccountKind.CONSUMPTION)
        ),
    )


def test_known_work_buy_and_sell_transfers() -> None:
    world = World(WorldConfig())
    mx, my = world.config.market_position
    agent = AgentState(id=7, position=(mx - 1, my), energy=11, money=1)
    economy = MarketEconomy(energy_cap=100)
    assert economy.market == MarketState(food=100, treasury=1000, jobs=5)

    economy, agent = economy.apply(agent, Action.WORK, world)
    assert agent.money == 3 and economy.market == MarketState(100, 998, 4)
    economy, agent = economy.apply(agent, Action.BUY, world)
    assert (
        agent.money == 0
        and agent.food == 1
        and economy.market == MarketState(99, 1001, 4)
    )
    economy, agent = economy.apply(agent, Action.SELL, world)
    assert (
        agent.money == 2
        and agent.food == 0
        and economy.market == MarketState(100, 999, 4)
    )

    account = Account(AccountKind.AGENT, agent.id)
    market = Account(AccountKind.MARKET)
    treasury = Account(AccountKind.TREASURY)
    assert economy.entries == (
        LedgerEntry(0, Action.WORK, Commodity.CREDITS, 2, treasury, account),
        LedgerEntry(0, Action.BUY, Commodity.FOOD, 1, market, account),
        LedgerEntry(0, Action.BUY, Commodity.CREDITS, 3, account, treasury),
        LedgerEntry(0, Action.SELL, Commodity.FOOD, 1, account, market),
        LedgerEntry(0, Action.SELL, Commodity.CREDITS, 2, treasury, account),
    )


@pytest.mark.parametrize(
    ("action", "market", "food", "money", "energy", "reason"),
    [
        (Action.HARVEST, MarketState(), 10, 3, 20, "agent inventory full"),
        (Action.HARVEST, MarketState(), 0, 3, 20, "patch out of food"),
        (Action.EAT, MarketState(), 0, 3, 20, "agent out of food"),
        (Action.EAT, MarketState(), 1, 3, 100, "energy is full"),
        (Action.BUY, MarketState(food=0), 0, 3, 20, "market out of food"),
        (Action.BUY, MarketState(), 10, 3, 20, "agent inventory full"),
        (Action.BUY, MarketState(), 0, 2, 20, "insufficient agent funds"),
        (Action.SELL, MarketState(), 0, 3, 20, "agent out of food"),
        (Action.SELL, MarketState(food=200), 1, 3, 20, "market inventory full"),
        (Action.SELL, MarketState(treasury=1), 1, 3, 20, "insufficient treasury funds"),
        (Action.WORK, MarketState(jobs=0), 0, 3, 20, "no jobs remaining"),
        (Action.WORK, MarketState(treasury=1), 0, 3, 20, "insufficient treasury funds"),
    ],
)
def test_unavailable_actions_leave_resources_intact(
    action: Action, market: MarketState, food: int, money: int, energy: int, reason: str
) -> None:
    world = World(WorldConfig())
    view = WorldView(world.config, world.patches)
    initial_patches = dict(view.patches)
    agent = AgentState(0, world.config.market_position, energy, money, food=food)
    economy = MarketEconomy(energy_cap=100, market=market)
    assert economy.blocked_reason(agent, action, view) == reason
    with pytest.raises(ValueError, match=reason):
        economy.apply(agent, action, world)
    assert economy.market == market and economy.entries == ()
    assert view.patches == initial_patches


def test_market_range_includes_cardinals_and_excludes_diagonals() -> None:
    world = World(WorldConfig())
    view = WorldView(world.config, world.patches)
    x, y = world.config.market_position
    economy = MarketEconomy(energy_cap=100)
    agent = AgentState(0, (x, y), 100, 10, food=1)
    for action in (Action.WORK, Action.BUY, Action.SELL):
        for dx, dy in ((0, 0), (1, 0), (0, 1), (-1, 0), (0, -1)):
            nearby = replace(agent, position=(x + dx, y + dy))
            assert economy.blocked_reason(nearby, action, view) is None
        for position in ((x + 1, y + 1), (x + 2, y), (x, y - 2)):
            distant = replace(agent, position=position)
            assert (
                economy.blocked_reason(distant, action, view) == "outside market range"
            )


def work_if_legal(_: Snapshot, agent: AgentState, legal: tuple[Action, ...]) -> Action:
    return Action.WORK if Action.WORK in legal else Action.WAIT


def test_last_payable_job_revalidates_shared_treasury() -> None:
    sim = Simulation(
        WorldConfig(10, 10),
        AgentConfig(population=500, initial_money=0),
        MarketEconomy(energy_cap=100, market=MarketState(treasury=2)),
    )
    tick = sim.step(work_if_legal)
    orders = [outcome for outcome in tick.outcomes if outcome.intended is Action.WORK]
    assert len(orders) > 1
    assert orders[0].executed is Action.WORK
    assert all(order.executed is Action.WAIT for order in orders[1:])
    assert {order.conflict_reason for order in orders[1:]} == {
        "insufficient treasury funds"
    }
    assert tick.snapshot.market == MarketState(treasury=0, jobs=4)
    assert sum(agent.money for agent in tick.snapshot.agents) == 2
    assert [entry.amount for entry in tick.ledger if entry.reason is Action.WORK] == [2]


def test_agents_contesting_the_same_patch_only_take_available_food() -> None:
    sim = Simulation.with_market(WorldConfig(10, 10), AgentConfig(population=500))
    tick = sim.step(
        lambda snapshot, agent, legal: (
            Action.HARVEST if Action.HARVEST in legal else Action.WAIT
        )
    )
    harvests = [entry for entry in tick.ledger if entry.reason is Action.HARVEST]
    patch_harvests = Counter(entry.source.key for entry in harvests)
    assert max(patch_harvests.values()) == 6
    assert any(
        outcome.conflict_reason == "patch out of food" for outcome in tick.outcomes
    )
    assert len(harvests) == sum(agent.food for agent in tick.snapshot.agents)
    for position, stock in tick.snapshot.world.patches.items():
        assert stock == 6 - patch_harvests[position]


def test_job_capacity_resets_before_each_decision_snapshot() -> None:
    sim = Simulation.with_market(WorldConfig(10, 10), AgentConfig(population=500))
    for tick_index in range(2):

        def choose(
            snapshot: Snapshot, agent: AgentState, legal: tuple[Action, ...]
        ) -> Action:
            assert snapshot.market == MarketState(
                treasury=1000 - tick_index * 10, jobs=5
            )
            return work_if_legal(snapshot, agent, legal)

        tick = sim.step(choose)
        assert sum(outcome.executed is Action.WORK for outcome in tick.outcomes) == 5
        assert "no jobs remaining" in {
            outcome.conflict_reason for outcome in tick.outcomes
        }
        assert tick.snapshot.market == MarketState(
            treasury=1000 - (tick_index + 1) * 10, jobs=0
        )


def test_last_market_unit_and_death_settle_in_same_tick() -> None:
    world = WorldConfig(10, 10)
    config = AgentConfig(population=500, initial_energy=2)
    sim = Simulation(world, config, MarketEconomy(100, MarketState(food=1)))
    tick = sim.step(
        lambda snapshot, agent, legal: (
            Action.BUY if Action.BUY in legal else Action.WAIT
        )
    )

    orders = [outcome for outcome in tick.outcomes if outcome.intended is Action.BUY]
    assert len(orders) > 1 and orders[0].executed is Action.BUY
    assert {order.conflict_reason for order in orders[1:]} == {"market out of food"}
    assert tick.snapshot.market == MarketState(food=0, treasury=26_000)
    assert all(
        not agent.alive and agent.money == agent.food == 0
        for agent in tick.snapshot.agents
    )
    death_entries = [
        entry for entry in tick.ledger if entry.reason is LedgerReason.DEATH
    ]
    assert len(death_entries) == config.population + 1
    assert (
        sum(
            entry.amount
            for entry in death_entries
            if entry.commodity is Commodity.CREDITS
        )
        == 24_997
    )
    assert (
        sum(
            entry.amount for entry in death_entries if entry.commodity is Commodity.FOOD
        )
        == 1
    )
    assert all(
        entry.destination.kind in (AccountKind.SPOILAGE, AccountKind.TREASURY)
        for entry in death_entries
    )


def test_market_invalid_decision_rolls_back_regeneration_jobs_and_ledger() -> None:
    sim = Simulation.with_market(WorldConfig(10, 10), AgentConfig(population=500))
    sim.step(work_if_legal)
    prior = sim.snapshot()

    with pytest.raises(PolicyActionError):
        sim.step(lambda snapshot, agent, legal: Action.SELL)

    assert sim.snapshot() == prior
    retry = sim.step(work_if_legal)
    replicate = Simulation.with_market(WorldConfig(10, 10), AgentConfig(population=500))
    replicate.step(work_if_legal)
    assert retry == replicate.step(work_if_legal)


def replay(
    entries: tuple[LedgerEntry, ...],
    balances: Counter[tuple[Account, Commodity]],
    tick: int | None,
) -> None:
    for entry in entries:
        assert (
            entry.tick == tick
            and entry.amount > 0
            and entry.source != entry.destination
        )
        balances[entry.source, entry.commodity] -= entry.amount
        balances[entry.destination, entry.commodity] += entry.amount
        if entry.source.kind not in (
            AccountKind.INITIALIZATION,
            AccountKind.REGENERATION,
        ):
            assert balances[entry.source, entry.commodity] >= 0


def assert_physical_balances(
    snapshot: Snapshot,
    balances: Counter[tuple[Account, Commodity]],
    initial_credits: int,
) -> None:
    market = snapshot.market
    assert market is not None
    assert 0 <= market.jobs <= 5
    assert 0 <= market.food <= 200 and market.treasury >= 0
    assert balances[Account(AccountKind.MARKET), Commodity.FOOD] == market.food
    assert balances[Account(AccountKind.TREASURY), Commodity.CREDITS] == market.treasury
    for position, stock in snapshot.world.patches.items():
        assert 0 <= stock <= 10
        assert balances[Account(AccountKind.PATCH, position), Commodity.FOOD] == stock
    for agent in snapshot.agents:
        account = Account(AccountKind.AGENT, agent.id)
        assert agent.money >= 0 and 0 <= agent.food <= agent.food_capacity
        assert balances[account, Commodity.FOOD] == agent.food
        assert balances[account, Commodity.CREDITS] == agent.money
        if not agent.alive:
            assert agent.food == agent.money == 0
    assert (
        market.treasury + sum(a.money for a in snapshot.agents if a.alive)
        == initial_credits
    )
    source_food = -sum(
        balances[Account(kind), Commodity.FOOD]
        for kind in (AccountKind.INITIALIZATION, AccountKind.REGENERATION)
    )
    sink_food = sum(
        balances[Account(kind), Commodity.FOOD]
        for kind in (AccountKind.CONSUMPTION, AccountKind.SPOILAGE)
    )
    assert source_food - sink_food == market.food + sum(
        snapshot.world.patches.values()
    ) + sum(a.food for a in snapshot.agents)


@pytest.mark.parametrize("seed", [0, 1, 42, (1 << 64) - 1])
@pytest.mark.parametrize("seasonal", [False, True])
def test_ledger_reconciles_every_account_through_seeded_runs(
    seed: int, seasonal: bool
) -> None:
    config = AgentConfig(population=40, duration=100, energy_cap=37, initial_energy=37)
    world = (
        WorldConfig(
            10, 11, seed, ruleset=SEASONAL_WORLD_RULESET_VERSION, seasonal_regrowth=True
        )
        if seasonal
        else WorldConfig(10, 11, seed)
    )
    sim = Simulation.with_market(world, config)
    rng = Random(seed)
    balances: Counter[tuple[Account, Commodity]] = Counter()
    initial_credits = 1000 + config.initial_money * config.population
    replay(sim.initial_ledger, balances, None)
    assert_physical_balances(sim.snapshot(), balances, initial_credits)

    while sim.stop_reason is None:
        tick = sim.step(lambda snapshot, agent, legal: rng.choice(legal))
        replay(tick.ledger, balances, tick.tick)
        assert_physical_balances(tick.snapshot, balances, initial_credits)
        assert tick.food_regenerated == sum(
            entry.amount
            for entry in tick.ledger
            if entry.reason is LedgerReason.REGENERATION
        )
