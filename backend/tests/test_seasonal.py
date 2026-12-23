from fractions import Fraction

import pytest

from swarmlab.experiment import ExperimentConfig, PolicyKind
from swarmlab.seasonal_study import evaluation_seeds, mechanism, run_arm
from swarmlab.simulation.agents import Action, AgentConfig
from swarmlab.simulation.events import EventKind, Multiplier, ScheduledEvent
from swarmlab.simulation.ledger import LedgerReason
from swarmlab.simulation.scheduler import PolicyActionError, Simulation
from swarmlab.simulation.world import (
    PATCH_CAPACITY,
    SEASONAL_WORLD_RULESET_VERSION,
    World,
    WorldConfig,
)


def seasonal_world() -> WorldConfig:
    return WorldConfig(
        12, 12, 42, ruleset=SEASONAL_WORLD_RULESET_VERSION, seasonal_regrowth=True
    )


def test_exact_carry_and_season_boundary() -> None:
    config = seasonal_world()
    west, east = (0, 0), (6, 0)
    assert config.regrowth_rate(west, 24) == Fraction(3, 2)
    assert config.regrowth_rate(east, 24) == Fraction(1, 2)
    assert config.regrowth_rate(west, 25) == Fraction(1, 2)
    assert config.regrowth_rate(east, 49) == Fraction(3, 2)
    assert config.regrowth_rate(west, 50) == Fraction(3, 2)

    world = World(config)
    patch = next(p for p in world.patches if p[0] >= 6)
    world.regenerate_food_v2(0)
    assert world.food_at(patch) == 5
    world.regenerate_food_v2(1, {patch: Fraction(0)})
    assert world.food_at(patch) == 5
    world.regenerate_food_v2(2)
    assert world.food_at(patch) == 6
    capped = World(config)
    capped.regenerate_food_v2(0, {patch: Fraction(100)})
    assert capped.food_at(patch) == 9
    capped.regenerate_food_v2(1)
    capped.regenerate_food_v2(2)
    assert capped.food_at(patch) == PATCH_CAPACITY
    capped.regenerate_food_v2(3)
    capped.harvest_food(patch)
    capped.regenerate_food_v2(4)
    assert capped.food_at(patch) == PATCH_CAPACITY - 1


def test_overlapping_events_and_rejected_tick_preserve_staged_credit() -> None:
    events = (
        ScheduledEvent(
            "shortage", EventKind.SCARCITY, 0, 100, regeneration=Multiplier(1, 2)
        ),
        ScheduledEvent(
            "recovery", EventKind.RECOVERY, 0, 100, regeneration=Multiplier(3, 2)
        ),
    )
    config = seasonal_world()
    agents = AgentConfig(population=10, duration=100)
    actual = Simulation.with_market(config, agents, events=events)
    expected = Simulation.with_market(config, agents, events=events)

    with pytest.raises(PolicyActionError):
        actual.step(lambda *_: Action.EAT)
    patch = next(p for p in actual.snapshot().world.patches if p[0] >= 6)
    stocks = []
    for _ in range(4):
        tick = actual.step(lambda *_: Action.WAIT)
        reference = expected.step(lambda *_: Action.WAIT)
        assert tick == reference
        assert tick.food_regenerated == sum(
            row.amount for row in tick.ledger if row.reason is LedgerReason.REGENERATION
        )
        stocks.append(tick.snapshot.world.patches[patch])
    # East's half-rate times the two overlapping event factors is 3/8.
    assert stocks == [5, 5, 6, 6]


def test_constant_and_seasonal_runner_match_initial_world() -> None:
    seeds = evaluation_seeds()
    assert len(set(seeds)) == 30
    assert 42 not in seeds
    control_hash, control, _, _ = run_arm(42, seasonal=False)
    treatment_hash, treatment, _, _ = run_arm(42, seasonal=True)
    assert control_hash == treatment_hash
    assert (
        mechanism(control)["food_regenerated"]
        != mechanism(treatment)["food_regenerated"]
    )
    assert len(control) == len(treatment) == 200


def test_v1_is_default_and_cannot_enable_seasons() -> None:
    assert WorldConfig().ruleset == 1
    with pytest.raises(ValueError, match="requires world ruleset v2"):
        WorldConfig(seasonal_regrowth=True)


def test_seasonal_world_preserves_its_record_and_rejects_v1_checkpoints() -> None:
    config = ExperimentConfig(seasonal_world(), AgentConfig(), PolicyKind.HEURISTIC)
    assert config.record()["worldRulesetVersion"] == 2
    assert config.record()["seasonalRegrowth"] is True
    with pytest.raises(ValueError, match="world ruleset v2 supports baseline policies"):
        ExperimentConfig(seasonal_world(), AgentConfig(), PolicyKind.Q_LEARNING)
