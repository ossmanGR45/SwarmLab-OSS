from dataclasses import replace

import pytest

from swarmlab.simulation.agents import Action, AgentConfig, AgentState
from swarmlab.simulation.baselines import HeuristicPolicy
from swarmlab.simulation.economy import MarketState
from swarmlab.simulation.episode import PolicyEpisode
from swarmlab.simulation.ledger import Account, AccountKind, Commodity, LedgerEntry
from swarmlab.simulation.metrics import MetricsCollector, Ratio, ShockWindow
from swarmlab.simulation.policy import RewardComponent, Transition
from swarmlab.simulation.rewards import QLearningReward
from swarmlab.simulation.scheduler import Simulation, Snapshot, StopReason, TickResult
from swarmlab.simulation.world import WorldConfig, WorldView


def initial(*, food: int = 0, balances: tuple[int, ...] = (0, 0)) -> Snapshot:
    return Snapshot(
        0,
        WorldView(WorldConfig(), {}),
        tuple(
            AgentState(index, (0, 0), 100, money)
            for index, money in enumerate(balances)
        ),
        MarketState(food=food),
    )


def tick(
    before: Snapshot,
    index: int,
    energy: int,
    stop: StopReason | None = None,
    *,
    ledger: tuple[LedgerEntry, ...] = (),
) -> TickResult:
    after = replace(
        before,
        tick=index + 1,
        agents=tuple(replace(agent, energy=energy) for agent in before.agents),
    )
    return TickResult(index, 0, (), (), after, stop, ledger)


def test_hand_calculated_inequality_trades_efficiency_and_rewards() -> None:
    start = initial(food=5, balances=(0, 2, 4, 6))
    metrics = MetricsCollector(start, 2)
    agent = Account(AccountKind.AGENT, 0)
    market = Account(AccountKind.MARKET)
    treasury = Account(AccountKind.TREASURY)
    ledger = (
        LedgerEntry(0, Action.BUY, Commodity.FOOD, 1, market, agent),
        LedgerEntry(0, Action.BUY, Commodity.CREDITS, 3, agent, treasury),
        LedgerEntry(0, Action.SELL, Commodity.FOOD, 1, agent, market),
        LedgerEntry(0, Action.SELL, Commodity.CREDITS, 2, treasury, agent),
        LedgerEntry(0, Action.WORK, Commodity.CREDITS, 2, treasury, agent),
        LedgerEntry(
            0, Action.EAT, Commodity.FOOD, 1, agent, Account(AccountKind.CONSUMPTION)
        ),
    )
    first = metrics.record(
        tick(start, 0, 70, ledger=ledger), (RewardComponent("energy", 2),)
    )
    values = first.metrics
    assert values.survival == Ratio(1, 4, 4)
    assert values.mean_energy == Ratio(70, 280, 4)
    assert values.median_wealth == 3
    assert values.gini == pytest.approx(5 / 12)
    assert (values.trade_food, values.trade_credits) == (2, 5)
    assert values.resource_efficiency == Ratio(0.2, 1, 5)
    assert values.cumulative_reward == Ratio(0.5, 2, 4)
    assert values.reward_components[0].count == 1
    second = metrics.record(
        tick(start, 1, 70, StopReason.TIME_LIMIT), (RewardComponent("energy", -1),)
    )
    assert second.metrics.cumulative_reward == Ratio(0.25, 1, 4)
    assert second.metrics.reward_components[0].count == 2
    assert metrics.coverage().resource_efficiency == Ratio(0.2, 1, 5)


def test_extinction_and_zero_denominators_remain_distinct() -> None:
    start = initial(balances=(1, 99))
    collector = MetricsCollector(start, 3, measure_survivor_wealth=True)
    assert (
        collector.coverage().horizon_survival.undefined_reason == "horizon_unobserved"
    )
    sample = collector.record(tick(start, 0, 0, StopReason.EXTINCTION))
    assert sample.metrics.mean_energy == Ratio(None, 0, 0, "no_living_agents")
    assert sample.metrics.resource_efficiency == Ratio(None, 0, 0, "no_food_available")
    assert sample.metrics.cumulative_reward.undefined_reason == "rewards_unavailable"
    assert sample.metrics.gini == 0 and sample.metrics.median_wealth == 0
    assert sample.metrics.survivor_wealth is not None
    assert sample.metrics.survivor_wealth.undefined_reason == "no_living_agents"
    coverage = collector.coverage()
    assert coverage.terminal_reason is StopReason.EXTINCTION
    assert coverage.ticks_observed == 1 and coverage.target_ticks == 3
    assert coverage.horizon_survival == Ratio(0, 0, 2)
    assert coverage.snapshots_sampled == 2


def test_recovery_requires_five_consecutive_ticks_at_exact_threshold() -> None:
    start = initial()
    collector = MetricsCollector(start, 35, snapshot_every=5, shock=ShockWindow(20, 22))
    sampled = []
    for index in range(35):
        energy = 100 if index < 20 else 89 if index in (20, 21, 24) else 90
        stop = StopReason.TIME_LIMIT if index == 34 else None
        sample = collector.record(tick(start, index, energy, stop))
        if sample.snapshot is not None:
            sampled.append(sample.snapshot.tick)
        if index == 28:
            assert collector.coverage().recovery.ticks is None
    assert sampled == [5, 10, 15, 20, 25, 30, 35]
    coverage = collector.coverage()
    assert coverage.snapshots_sampled == 8 and coverage.ticks_observed == 35
    assert coverage.recovery.ticks == 3
    assert coverage.recovery.baseline_ticks == 20 and coverage.recovery.threshold == 90


@pytest.mark.parametrize(
    ("trigger", "end", "ticks_observed", "stop", "reason"),
    [
        (0, 1, 30, StopReason.TIME_LIMIT, "missing_baseline"),
        (20, 21, 30, StopReason.TIME_LIMIT, "not_observed_by_horizon"),
        (20, 21, 24, StopReason.EXTINCTION, "extinction"),
        (20, 21, 24, None, "run_incomplete"),
    ],
)
def test_recovery_undefined_reasons(
    trigger: int, end: int, ticks_observed: int, stop: StopReason | None, reason: str
) -> None:
    start = initial()
    collector = MetricsCollector(start, 30, shock=ShockWindow(trigger, end))
    for index in range(ticks_observed):
        last = index + 1 == ticks_observed
        energy = (
            100
            if index < trigger
            else 0
            if last and stop is StopReason.EXTINCTION
            else 89
        )
        collector.record(tick(start, index, energy, stop if last else None))
    assert collector.coverage().recovery.undefined_reason == reason


def test_frozen_episode_can_record_rewards_without_learning() -> None:
    class NoLearning(HeuristicPolicy):
        def learn(self, transition: Transition) -> None:
            pytest.fail("a measurement must not enable learning")

    world, config = WorldConfig(), AgentConfig(population=10, duration=100)
    simulation = Simulation.with_market(world, config)
    unmeasured = PolicyEpisode(simulation, NoLearning(), seed=world.root_seed)
    assert unmeasured.last_rewards is None
    first = unmeasured.step()
    assert unmeasured.last_rewards is None
    assert first.tick == 0
    simulation = Simulation.with_market(world, config)
    episode = PolicyEpisode(
        simulation,
        NoLearning(),
        seed=world.root_seed,
        reward=QLearningReward(config.energy_cap),
        measure_rewards=True,
    )
    collector = MetricsCollector(simulation.snapshot(), config.duration)
    result = episode.step()
    sample = collector.record(result, episode.last_rewards)
    assert sample.metrics.cumulative_reward.value is not None
    assert len(sample.metrics.reward_components) == 5
    assert all(
        component.count == config.population
        for component in sample.metrics.reward_components
    )
    with pytest.raises(ValueError, match="consecutive"):
        collector.record(result)


def test_large_exact_balances_and_unfinished_recovery_window() -> None:
    money = 10**310
    start = initial(balances=(money, money + 1))
    collector = MetricsCollector(start, 30, shock=ShockWindow(22, 24))
    assert collector.coverage().recovery.undefined_reason == "run_incomplete"
    sample = collector.record(tick(start, 0, money))
    assert sample.metrics.median_wealth == f"{money}.5"
    assert sample.metrics.mean_energy.value == money
