from dataclasses import replace

import pytest
from pydantic import ValidationError

from swarmlab.api.models import ConfigInput
from swarmlab.simulation.agents import Action, AgentConfig, move_destination
from swarmlab.simulation.scheduler import PolicyActionError, Simulation, StopReason
from swarmlab.simulation.world import TRAVEL_WORLD_RULESET_VERSION, WorldConfig


@pytest.mark.parametrize(("cost", "expected_energy"), [(0, 8), (1, 7), (4, 4)])
def test_only_executed_moves_pay_the_configured_cost(
    cost: int, expected_energy: int
) -> None:
    world = WorldConfig(ruleset=TRAVEL_WORLD_RULESET_VERSION, movement_energy_cost=cost)
    sim = Simulation.with_market(world, AgentConfig(population=10, initial_energy=10))
    initial = sim.snapshot()
    tick = sim.step(
        lambda snapshot, agent, legal: (
            next(action for action in legal if move_destination(agent.position, action))
            if agent.id % 2 == 0
            else Action.WAIT
        )
    )
    for before, after in zip(initial.agents, tick.snapshot.agents, strict=True):
        if before.id % 2 == 0:
            assert after.position != before.position
            assert after.energy == expected_energy
        else:
            assert after == replace(before, energy=8, age=1, action_count=1)


def test_affordability_is_in_the_mask_and_spending_last_energy_is_legal() -> None:
    world = WorldConfig(ruleset=TRAVEL_WORLD_RULESET_VERSION, movement_energy_cost=4)
    agents = AgentConfig(population=10, initial_energy=3)
    sim = Simulation.with_market(world, agents)
    initial = sim.snapshot()
    with pytest.raises(PolicyActionError):
        sim.step(lambda *_: Action.MOVE_NORTH)
    assert sim.snapshot() == initial

    def wait(_snapshot, agent, legal):
        assert all(move_destination(agent.position, action) is None for action in legal)
        return Action.WAIT

    assert all(agent.energy == 1 for agent in sim.step(wait).snapshot.agents)
    exact = Simulation.with_market(world, replace(agents, initial_energy=4))
    tick = exact.step(
        lambda snapshot, agent, legal: next(
            action for action in legal if move_destination(agent.position, action)
        )
    )
    assert tick.stop_reason is StopReason.EXTINCTION
    assert all(agent.energy == 0 for agent in tick.snapshot.agents)


def test_v3_wire_identity_includes_cost_and_v2_keeps_its_original_fields() -> None:
    common = {"seed": "42", "seasonalRegrowth": False}
    original = ConfigInput.model_validate({**common, "worldRulesetVersion": 2})
    assert "movementEnergyCost" not in original.model_dump()
    assert "movementEnergyCost" not in original.domain().record()
    assert original.domain().world.movement_energy_cost == 1

    for cost in (0, 4, 10):
        config = ConfigInput.model_validate(
            {**common, "worldRulesetVersion": 3, "movementEnergyCost": cost},
        )
        assert config.domain().record()["movementEnergyCost"] == cost
        assert config.model_dump()["movementEnergyCost"] == cost

    for invalid in (
        {},
        {"movementEnergyCost": -1},
        {"movementEnergyCost": 11},
        {"movementEnergyCost": True},
        {"movementEnergyCost": 4.0},
        {"movementEnergyCost": 4, "policy": "q_learning"},
    ):
        with pytest.raises(ValidationError):
            ConfigInput.model_validate({**common, "worldRulesetVersion": 3, **invalid})
    with pytest.raises(ValidationError):
        ConfigInput.model_validate(
            {**common, "worldRulesetVersion": 2, "movementEnergyCost": 1}
        )
    with pytest.raises(ValueError, match="requires world ruleset v3"):
        WorldConfig(ruleset=2, movement_energy_cost=4)
