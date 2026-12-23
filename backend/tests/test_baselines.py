from dataclasses import replace
from types import MappingProxyType

import pytest

from swarmlab.simulation.agents import Action, AgentConfig, AgentState
from swarmlab.simulation.baselines import RandomPolicy, heuristic_action
from swarmlab.simulation.scheduler import Simulation, Snapshot
from swarmlab.simulation.world import WorldConfig, WorldView


@pytest.mark.parametrize(
    ("energy", "food", "money", "legal", "expected"),
    [
        (50, 2, 3, (Action.HARVEST, Action.EAT, Action.BUY), Action.EAT),
        (51, 2, 3, (Action.HARVEST, Action.EAT, Action.BUY), Action.HARVEST),
        (51, 2, 3, (Action.BUY, Action.WORK), Action.BUY),
        (51, 3, 4, (Action.BUY, Action.WORK), Action.WORK),
        (51, 6, 5, (Action.WORK, Action.SELL), Action.SELL),
        (51, 5, 5, (Action.WORK, Action.SELL, Action.REST), Action.REST),
    ],
)
def test_heuristic_priority_thresholds_and_legal_mask(
    energy: int, food: int, money: int, legal: tuple[Action, ...], expected: Action
) -> None:
    world = WorldConfig()
    agent = AgentState(0, world.market_position, energy, money, food=food)
    snapshot = Snapshot(0, WorldView(world, MappingProxyType({})), (agent,))
    assert heuristic_action(snapshot, agent, (*legal, Action.WAIT)) is expected


def test_heuristic_navigation_and_fallback_order() -> None:
    world = WorldConfig()
    agent = AgentState(0, (5, 5), energy=40, money=4)
    fallback = (Action.REST, Action.WAIT)
    paths = (Action.MOVE_SOUTH, Action.MOVE_EAST, Action.MOVE_NORTH, *fallback)
    stocked = WorldView(world, MappingProxyType({(5, 4): 2, (6, 5): 5}))
    view = Snapshot(0, stocked, (agent,))
    assert heuristic_action(view, agent, paths) is Action.MOVE_NORTH
    assert heuristic_action(view, agent, paths[:-3] + fallback) is Action.MOVE_EAST

    empty = replace(view, world=WorldView(world, MappingProxyType({})))
    assert heuristic_action(empty, agent, paths) is Action.MOVE_EAST
    assert heuristic_action(empty, replace(agent, money=5), paths) is Action.MOVE_NORTH
    assert (
        heuristic_action(empty, replace(agent, energy=51, money=5), paths)
        is Action.REST
    )
    assert heuristic_action(empty, agent, (Action.WAIT,)) is Action.WAIT
    near_market = replace(agent, position=(9, 10), energy=51)
    assert heuristic_action(empty, near_market, paths) is Action.REST


def test_random_streams_are_per_agent_and_use_only_legal_choices() -> None:
    world = WorldConfig(root_seed=88)
    snapshot = Simulation.with_market(world).snapshot()
    first, second = snapshot.agents[:2]
    legal = (Action.MOVE_NORTH, Action.MOVE_EAST, Action.WAIT)
    policy = RandomPolicy(world.root_seed)
    replicate = RandomPolicy(world.root_seed)
    expected = [replicate(snapshot, second, legal) for _ in range(20)]

    for expected_action in expected:
        assert policy(snapshot, first, legal) in legal
        assert policy(snapshot, first, (Action.WAIT,)) is Action.WAIT
        assert policy(snapshot, second, legal) is expected_action
    changed = RandomPolicy(89)
    assert [changed(snapshot, second, legal) for _ in range(20)] != expected
    assert set(expected) == set(legal)


def test_extra_policy_draws_leave_world_and_resolution_streams_intact() -> None:
    world = WorldConfig(10, 11, 42)
    config = AgentConfig(population=10)
    policy = RandomPolicy(world.root_seed)
    baseline = Simulation.with_market(world, config)
    extra_draws = Simulation.with_market(world, config)
    assert extra_draws.snapshot() == baseline.snapshot()

    def choose(
        snapshot: Snapshot, agent: AgentState, legal: tuple[Action, ...]
    ) -> Action:
        for _ in range(agent.id + 1):
            policy(snapshot, agent, legal)
        return Action.WAIT

    for _ in range(4):
        assert extra_draws.step(choose) == baseline.step(
            lambda snapshot, agent, legal: Action.WAIT
        )
