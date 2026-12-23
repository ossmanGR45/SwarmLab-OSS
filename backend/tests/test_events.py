from dataclasses import replace

import pytest

from swarmlab.simulation.agents import Action, AgentConfig, AgentState
from swarmlab.simulation.baselines import RandomPolicy
from swarmlab.simulation.economy import MarketEconomy
from swarmlab.simulation.episode import PolicyEpisode
from swarmlab.simulation.events import (
    EventKind,
    MarketFactors,
    Multiplier,
    Region,
    ScheduledEvent,
)
from swarmlab.simulation.ledger import Commodity, LedgerReason
from swarmlab.simulation.scheduler import Simulation, Snapshot, StopReason
from swarmlab.simulation.world import PATCH_CAPACITY, WorldConfig

WORLD = WorldConfig(10, 10, 42)
AGENTS = AgentConfig(population=10, duration=100)


def wait(snapshot: Snapshot, agent: AgentState, legal: tuple[Action, ...]) -> Action:
    return Action.WAIT


def scarcity(event_id: str, trigger: int, duration: int) -> ScheduledEvent:
    return ScheduledEvent(
        event_id, EventKind.SCARCITY, trigger, duration, Multiplier(0)
    )


def test_half_open_window_and_stock_carry_forward() -> None:
    sim = Simulation.with_market(WORLD, AGENTS, events=(scarcity("drought", 1, 2),))
    patches = len(sim.snapshot().world.patches)
    ticks = [sim.step(wait) for _ in range(5)]
    assert [tick.active_event_ids for tick in ticks] == [
        (),
        ("drought",),
        ("drought",),
        (),
        (),
    ]
    assert [tick.food_regenerated for tick in ticks] == [
        patches,
        0,
        0,
        patches,
        patches,
    ]
    assert [set(tick.snapshot.world.patches.values()) for tick in ticks] == [
        {6},
        {6},
        {6},
        {7},
        {8},
    ]
    for tick in ticks:
        assert sum(entry.amount for entry in tick.ledger) == tick.food_regenerated
        assert all(entry.reason is LedgerReason.REGENERATION for entry in tick.ledger)


def test_local_shortage_is_half_open_and_combines_with_global_events() -> None:
    region = Region(1, 5, 6, 8)
    local = ScheduledEvent(
        "local", EventKind.LOCALIZED_SHORTAGE, 0, 2, Multiplier(1, 2), region
    )
    recovery = ScheduledEvent("boost", EventKind.RECOVERY, 0, 1, Multiplier(2))
    sim = Simulation.with_market(WORLD, AGENTS, events=(local, recovery))
    inside = {(1, 5), (5, 6), (1, 7), (3, 7), (4, 7)}
    first = sim.step(wait)
    assert first.active_event_ids == ("boost", "local")
    for position, stock in first.snapshot.world.patches.items():
        assert stock == (6 if position in inside else 7)
    second = sim.step(wait)
    assert second.active_event_ids == ("local",)
    for position, stock in second.snapshot.world.patches.items():
        assert stock == (6 if position in inside else 8)
    assert second.snapshot.world.patches[(6, 5)] == 8  # Exclusive east edge.
    assert second.snapshot.world.patches[(1, 8)] == 8  # Exclusive south edge.
    assert (2, 5) not in second.snapshot.world.patches  # No new patches.
    assert sim.step(wait).food_regenerated == len(second.snapshot.world.patches)


def test_overlap_caps_after_multiplication_and_rounds_once() -> None:
    events = (
        ScheduledEvent("a", EventKind.RECOVERY, 0, 3, Multiplier(4)),
        ScheduledEvent("b", EventKind.RECOVERY, 0, 3, Multiplier(4)),
        ScheduledEvent("c", EventKind.SCARCITY, 0, 3, Multiplier(1, 4)),
    )
    sim = Simulation.with_market(WORLD, AGENTS, events=events)
    reverse = Simulation.with_market(WORLD, AGENTS, events=tuple(reversed(events)))
    reference = Simulation.with_market(WORLD, AGENTS)
    count = len(sim.snapshot().world.patches)
    for expected in (4 * count, count, 0):
        tick = sim.step(wait)
        assert tick == reverse.step(wait)
        assert tick.food_regenerated == expected
        assert tuple(out.agent_id for out in tick.outcomes) == tuple(
            out.agent_id for out in reference.step(wait).outcomes
        )
    assert set(sim.snapshot().world.patches.values()) == {PATCH_CAPACITY}

    fractional = (
        ScheduledEvent("scarcity", EventKind.SCARCITY, 0, 1, Multiplier(3, 4)),
        ScheduledEvent("recovery", EventKind.RECOVERY, 0, 1, Multiplier(3, 2)),
    )
    run = Simulation.with_market(WORLD, AGENTS, events=fractional)
    assert run.step(wait).food_regenerated == count  # floor(9/8)


def test_crisis_resets_jobs_transfers_effective_terms_and_preserves_balances() -> None:
    crisis = ScheduledEvent(
        "market",
        EventKind.ECONOMIC_CRISIS,
        1,
        2,
        market=MarketFactors(
            buy_price=Multiplier(0),
            sell_price=Multiplier(3, 2),
            wage=Multiplier(0),
            jobs=Multiplier(1, 2),
        ),
    )
    agents = replace(AGENTS, population=500, initial_money=4)
    sim = Simulation.with_market(WORLD, agents, events=(crisis,))
    initial_credits = 1000 + agents.population * agents.initial_money
    for tick_index, action, expected_price in (
        (0, Action.BUY, 3),
        (1, Action.WORK, 1),
        (2, Action.SELL, 3),
        (3, Action.WORK, 2),
    ):
        tick = sim.step(
            lambda snapshot, agent, legal: action if action in legal else Action.WAIT
        )
        expected_jobs = 2 if tick_index in (1, 2) else 5
        assert tick.active_event_ids == (("market",) if tick_index in (1, 2) else ())
        credits = [
            entry.amount
            for entry in tick.ledger
            if entry.reason is action and entry.commodity is Commodity.CREDITS
        ]
        assert credits and set(credits) == {expected_price}
        market = tick.snapshot.market
        assert market is not None
        if action is Action.WORK:
            assert len(credits) == expected_jobs
            assert any(
                outcome.conflict_reason == "no jobs remaining"
                for outcome in tick.outcomes
            )
            assert market.jobs == 0
        assert (
            market.treasury + sum(agent.money for agent in tick.snapshot.agents)
            == initial_credits
        )


def test_crisis_buy_floor_affects_legal_mask_and_jobs_can_be_zero() -> None:
    crisis = ScheduledEvent(
        "market",
        EventKind.ECONOMIC_CRISIS,
        0,
        1,
        market=MarketFactors(
            buy_price=Multiplier(0), sell_price=Multiplier(4), jobs=Multiplier(0)
        ),
    )
    sim = Simulation.with_market(
        WORLD, replace(AGENTS, population=500, initial_money=7), events=(crisis,)
    )

    def prefer_buy(
        snapshot: Snapshot, agent: AgentState, legal: tuple[Action, ...]
    ) -> Action:
        assert snapshot.market is not None
        if snapshot.tick == 0:
            assert snapshot.market.jobs == 0
            assert Action.WORK not in legal and Action.BUY not in legal
        return Action.BUY if Action.BUY in legal else Action.WAIT

    assert all(
        outcome.executed is Action.WAIT for outcome in sim.step(prefer_buy).outcomes
    )
    assert any(
        outcome.executed is Action.BUY for outcome in sim.step(prefer_buy).outcomes
    )


def test_market_overlap_resets_all_terms_and_caps_jobs() -> None:
    first = ScheduledEvent(
        "first",
        EventKind.ECONOMIC_CRISIS,
        0,
        1,
        market=MarketFactors(wage=Multiplier(4), jobs=Multiplier(4)),
    )
    second = ScheduledEvent(
        "second",
        EventKind.ECONOMIC_CRISIS,
        0,
        2,
        market=MarketFactors(wage=Multiplier(2), jobs=Multiplier(2)),
    )
    sim = Simulation.with_market(WORLD, AGENTS, events=(first, second))
    for count in (20, 10, 5):
        market = sim.step(wait).snapshot.market
        assert market is not None and market.jobs == count


def test_last_trigger_is_clipped_at_run_horizon() -> None:
    events = (scarcity("last", 99, 10_000),)
    sim = Simulation.with_market(
        WORLD, replace(AGENTS, energy_cap=250, initial_energy=250), events=events
    )
    for _ in range(99):
        assert sim.step(wait).active_event_ids == ()
    last = sim.step(wait)
    assert last.tick == 99 and last.active_event_ids == ("last",)
    assert last.stop_reason is StopReason.TIME_LIMIT
    with pytest.raises(RuntimeError, match="stopped"):
        sim.step(wait)


def test_regeneration_changes_the_pre_action_harvest_mask() -> None:
    events = (
        scarcity("dry", 0, 1),
        ScheduledEvent("recovery", EventKind.RECOVERY, 1, 1, Multiplier(4)),
    )
    sim = Simulation.with_market(WORLD, replace(AGENTS, population=500), events=events)
    first = sim.step(
        lambda snapshot, agent, legal: (
            Action.HARVEST if Action.HARVEST in legal else Action.WAIT
        )
    )
    depleted = {
        position
        for position, stock in first.snapshot.world.patches.items()
        if stock == 0
    }
    assert depleted
    observed = set()

    def choose(
        snapshot: Snapshot, agent: AgentState, legal: tuple[Action, ...]
    ) -> Action:
        if agent.position in depleted:
            assert snapshot.world.patches[agent.position] == 4
            assert Action.HARVEST in legal
            observed.add(agent.position)
        return Action.WAIT

    sim.step(choose)
    assert observed == depleted


def test_unmodified_market_ticks_keep_the_existing_adapter_hook() -> None:
    calls = []

    class MarketAdapter(MarketEconomy):
        def begin_tick(self, tick: int) -> MarketEconomy:
            calls.append(tick)
            return super().begin_tick(tick)

    sim = Simulation(
        WORLD, AGENTS, MarketAdapter(energy_cap=100), events=(scarcity("dry", 0, 1),)
    )
    sim.step(wait)
    sim.step(wait)
    assert calls == [0, 1]


def test_failed_tick_does_not_publish_new_event_effects() -> None:
    events = (scarcity("drought", 1, 1),)
    sim = Simulation.with_market(WORLD, AGENTS, events=events)
    expected = Simulation.with_market(WORLD, AGENTS, events=events)
    assert sim.step(wait) == expected.step(wait)
    prior = sim.snapshot()

    def reject(result: object) -> None:
        raise RuntimeError("output rejected")

    with pytest.raises(RuntimeError, match="output rejected"):
        sim.step(wait, on_resolved=reject)
    assert sim.snapshot() == prior
    assert sim.step(wait) == expected.step(wait)
    assert sim.step(wait) == expected.step(wait)


def test_default_and_explicit_empty_schedule_have_identical_seeded_replay() -> None:
    first = Simulation.with_market(WORLD, AGENTS)
    second = Simulation.with_market(WORLD, AGENTS, events=())
    assert first.initial_ledger == second.initial_ledger
    policy = RandomPolicy(WORLD.root_seed)
    a = PolicyEpisode(first, policy, seed=WORLD.root_seed)
    b = PolicyEpisode(second, RandomPolicy(WORLD.root_seed), seed=WORLD.root_seed)
    while first.stop_reason is None:
        assert a.step() == b.step()


@pytest.mark.parametrize(
    "numerator,denominator",
    [(True, 1), (1, False), (-1, 2), (1, 0), (1001, 1000), (1, 1001), (5, 1)],
)
def test_invalid_rational_components_are_rejected(
    numerator: int, denominator: int
) -> None:
    with pytest.raises(ValueError, match="multiplier"):
        Multiplier(numerator, denominator)


@pytest.mark.parametrize(
    "changes",
    [
        {"event_id": ""},
        {"event_id": "x" * 65},
        {"event_id": "é"},
        {"event_id": "a/b"},
        {"trigger": True},
        {"trigger": -1},
        {"duration": False},
        {"duration": 0},
        {"duration": 10001},
        {"region": Region(0, 0, 1, 1)},
        {"kind": EventKind.LOCALIZED_SHORTAGE},
        {"kind": EventKind.RECOVERY},
        {"kind": EventKind.ECONOMIC_CRISIS},
        {"regeneration": Multiplier(2)},
        {"market": MarketFactors()},
    ],
)
def test_invalid_event_shapes_are_rejected(changes: dict[str, object]) -> None:
    with pytest.raises(ValueError):
        replace(scarcity("test", 0, 1), **changes)


@pytest.mark.parametrize(
    "coords", [(-1, 0, 1, 1), (0, 1, 1, 1), (0, 0, 0, 2), (False, 0, 1, 1)]
)
def test_invalid_region_coordinates_are_rejected(
    coords: tuple[int, int, int, int],
) -> None:
    with pytest.raises(ValueError, match="rectangle"):
        Region(*coords)


def test_schedule_validation_checks_count_grid_horizon_and_unique_ids() -> None:
    events = tuple(scarcity(str(i), 0, 1) for i in range(33))
    Simulation.with_market(WORLD, AGENTS, events=events[:32])
    with pytest.raises(ValueError, match="at most 32"):
        Simulation.with_market(WORLD, AGENTS, events=events)
    with pytest.raises(ValueError, match="unique"):
        Simulation.with_market(WORLD, AGENTS, events=(events[0], events[0]))
    with pytest.raises(ValueError, match="within the run"):
        Simulation.with_market(WORLD, AGENTS, events=(scarcity("too-late", 100, 1),))
    for region in (Region(0, 0, 11, 10), Region(0, 0, 10, 11)):
        outside = ScheduledEvent(
            "outside",
            EventKind.LOCALIZED_SHORTAGE,
            0,
            1,
            Multiplier(0),
            region,
        )
        with pytest.raises(ValueError, match="within the grid"):
            Simulation.with_market(WORLD, AGENTS, events=(outside,))
    crisis = ScheduledEvent("crisis", EventKind.ECONOMIC_CRISIS, 0, 1)
    with pytest.raises(ValueError, match="requires the market"):
        Simulation(WORLD, AGENTS, events=(crisis,))
